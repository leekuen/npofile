"""後台單筆頁的「AI 初判」區塊（LK-277）。只有管理員看得到。

Claude 的輸出、檔名、網址都是外部來的字：一律經 format_html 跳脫，連結只給 http(s)。
按鈕與勾選框屬於頁尾另一張表單 triage-form（templates/admin/community/triage_change_form.html，帶 CSRF），
不屬於後台原本的修改表單：在處理備註按 Enter 不會誤觸「照建議套用」。
"""

from __future__ import annotations

from django.conf import settings
from django.utils import timezone
from django.utils.html import format_html, format_html_join, linebreaks
from django.utils.safestring import mark_safe

from community.models import SubmissionTriage

from . import service, validate

OK, BAD, NA = "✔", "✘", "－"
ORIGIN = {"submission": "組織送的網址", "report": "回報貼的網址", "website": "登記官網"}
BOX = "border:1px solid var(--hairline-color,#ccc);border-radius:4px;padding:12px;margin:4px 0;max-width:960px"
ALERT = ("border:2px solid #ba2121;background:#fdecea;color:#ba2121;font-weight:bold;"
         "padding:8px 12px;margin:0 0 12px;border-radius:4px")
MUTED = "color:var(--body-quiet-color,#666)"
TABLE = "border-collapse:collapse;margin:8px 0;width:100%"


def _link(url: str, text: str | None = None):
    text = text or url
    if not (url or "").lower().startswith(("http://", "https://")):
        return format_html("{}", text[:120])
    return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', url, text[:120])


def _mark(ok) -> str:
    return OK if ok is True else BAD if ok is False else NA


def _buttons(t: SubmissionTriage | None, run_url: str, apply_url: str) -> str:
    out = []
    if t is not None and t.status == SubmissionTriage.Status.DONE and t.actions_ok:
        out.append(format_html(
            '<button type="submit" form="triage-form" class="default" formaction="{}" name="_triage_apply" value="1" '
            'style="margin-right:8px">照建議套用勾選的項目</button>', apply_url))
    # 送出時自動建、管理員還沒按過的排隊中也給按：只有訂閱權杖時，排程只跑按過的
    runnable = t is None or t.status in (SubmissionTriage.Status.DONE, SubmissionTriage.Status.FAILED) or (
        t.status == SubmissionTriage.Status.QUEUED and not t.requested)
    label = "請 Claude 初判" if t is None or not t.started_at else "重新初判"
    if runnable:
        out.append(format_html('<button type="submit" form="triage-form" class="button" formaction="{}" '
                               'name="_triage_run" value="1">{}</button>', run_url, label))
    return mark_safe("".join(out))


def render(target, run_url: str, apply_url: str) -> str:
    t = getattr(target, "triage", None) if target.pk else None
    ok, why = service.eligible(target)
    if not ok:
        return format_html('<span style="{}">{}</span>', MUTED, why)
    count = format_html('<p style="{}">今天已初判 {}／{} 筆</p>', MUTED, service.today_count(),
                        settings.TRIAGE_MAX_PER_DAY)
    if t is None:
        return format_html('<div style="{}"><p>還沒有初判。</p>{}{}</div>', BOX, _buttons(None, run_url, apply_url), count)
    if t.status == SubmissionTriage.Status.QUEUED:
        wait = ("（組織送的網址讀完後才會開始）" if t.submission_id
                and t.submission.status not in service.SUBMISSION_DONE else "")
        if not t.requested:  # 送出時自動建的：有 API 金鑰才會自動跑（後台看不到金鑰，照兩種情況講）
            return format_html('<div style="{}"><p>還沒有初判{}。正式站設了 API 金鑰時會自動排程初判；'
                               '只有訂閱權杖時要按下面的按鈕才會跑。</p>{}{}</div>',
                               BOX, wait, _buttons(t, run_url, apply_url), count)
        return format_html('<div style="{}"><p>排隊中{}：排程每 5 分鐘處理一筆，今天額度用完會排到明天。</p>{}</div>',
                           BOX, wait, count)
    if t.status == SubmissionTriage.Status.RUNNING:
        return format_html('<div style="{}"><p>初判中（{} 開始），通常要幾分鐘。重新整理頁面看結果。</p></div>',
                           BOX, timezone.localtime(t.started_at).strftime("%H:%M") if t.started_at else "")
    if t.status == SubmissionTriage.Status.FAILED:
        return format_html('<div style="{}"><p>{} 初判失敗：{}</p><p style="{}">這筆照舊人工處理。</p>{}{}</div>',
                           BOX, BAD, t.error, MUTED, _buttons(t, run_url, apply_url), count)
    return _result(t, run_url, apply_url, count)


def _result(t: SubmissionTriage, run_url: str, apply_url: str, count) -> str:
    parts = []
    if t.injection_suspected:
        parts.append(format_html('<div style="{}" role="alert">⚠ 有檔案或回報內容疑似藏了要 Claude 做事的指令。'
                                 '初判沒有照做，但請逐項確認再套用。</div>', ALERT))
    parts.append(format_html('<p><strong>結論：{}</strong>　<span style="{}">{}・{}</span></p>',
                             t.get_verdict_display(), MUTED, t.model,
                             timezone.localtime(t.finished_at).strftime("%Y-%m-%d %H:%M") if t.finished_at else ""))
    parts.append(mark_safe(linebreaks(t.reason, autoescape=True)))  # 先跳脫再換行

    # 讀到的檔
    rows = []
    for f in t.files:
        if f.get("error"):
            rows.append(format_html('<tr><td>{}</td><td>{}</td><td colspan="4">{} {}</td></tr>',
                                    f["no"], _link(f["url"]), BAD, f["error"]))
            continue
        ident = format_html("{} {}", _mark(f.get("ident_ok")), f.get("ident_why") or "有這個組織的統編或登記名稱"
                            if f.get("ident_ok") else f.get("ident_why") or "")
        source = format_html("{}{}", ORIGIN.get(f.get("origin"), ""),
                             "" if f.get("chain_ok") else "（不是從登記官網或送件網址連出去的）")
        quote = format_html('<br><span style="{}">「{}」</span>', MUTED, f["quote"]) if f.get("quote") else ""
        rows.append(format_html(
            "<tr><td>{}</td><td>{}{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
            f["no"], _link(f["url"], f.get("title") or f["url"]), quote,
            validate.CATEGORIES.get(f.get("category"), "沒判斷"), f.get("year_roc") or NA, ident, source))
    if rows:
        parts.append(format_html(
            '<table style="{}"><thead><tr><th>檔</th><th>標題</th><th>歸類</th><th>年度</th>'
            "<th>是不是這個組織的</th><th>從哪來</th></tr></thead><tbody>{}</tbody></table>",
            TABLE, mark_safe("".join(rows))))

    # 讀出的數字＋三條加總
    for fig in t.figures:
        nums = format_html_join("", "<tr><td>{}</td><td style=\"text-align:right\">{}</td></tr>",
                                ((k, f"{v:,}") for k, v in fig["figures"].items()))
        checks = format_html_join("", "<li>{} {}（{}）</li>",
                                  ((_mark(c["ok"]), c["name"], c["detail"]) for c in fig["checks"]))
        parts.append(format_html(
            '<details><summary>檔 {} 讀出的 {} 年數字{}</summary><table style="{}">{}</table><ul>{}</ul></details>',
            fig["file_no"], fig.get("year") or NA, "（組織提供時已讀過）" if fig.get("from_record") else "",
            TABLE, nums, checks))

    applied = t.status == SubmissionTriage.Status.APPLIED
    if t.actions_ok and not applied:
        boxes = format_html_join(
            "", '<li><label><input type="checkbox" form="triage-form" name="triage_action" value="{}" checked> {}</label></li>',
            ((a["id"], a["label"]) for a in t.actions_ok))
        parts.append(format_html("<p><strong>可以套用（伺服器驗過）</strong></p><ul style=\"list-style:none;padding-left:0\">{}</ul>",
                                 boxes))
    elif not applied:
        parts.append(format_html('<p style="{}">沒有可以一鍵套用的動作。</p>', MUTED))
    if t.actions_held:
        held = format_html_join("", "<li>{}<br><span style=\"{}\">{}</span></li>",
                                ((h["label"], MUTED, h["why"]) for h in t.actions_held))
        parts.append(format_html("<p><strong>只列建議、要人工處理</strong></p><ul>{}</ul>", held))
    if t.note_draft:
        parts.append(format_html('<p><strong>處理備註草稿</strong></p><p style="{}">{}</p>', MUTED, t.note_draft))
    if applied:
        done = t.before.get("done") or []
        skipped = t.before.get("skipped") or []
        parts.append(format_html(
            "<p><strong>{} 已照建議套用</strong>（{}・{}）</p><ul>{}{}</ul>", OK,
            t.applied_by.get_username() if t.applied_by else "", timezone.localtime(t.applied_at).strftime("%Y-%m-%d %H:%M") if t.applied_at else "",
            format_html_join("", "<li>{}</li>", ((d,) for d in done)),
            format_html_join("", "<li style=\"" + MUTED + "\">跳過：{}</li>", ((s,) for s in skipped))))
    else:
        parts.append(_buttons(t, run_url, apply_url))
        parts.append(count)
    return format_html('<div style="{}">{}</div>', BOX, mark_safe("".join(str(p) for p in parts)))
