"""第一篇新聞稿草稿（LK-189）：只放草稿，管理員在後台看過、改好自己發布。數字是 2026-12-02 首頁的數字。
「關於 NPOFile」與媒體聯絡不寫在內文：每篇文末會自動接後台「新聞室設定」的標準簡介與聯絡方式。"""

from django.db import migrations

SLUG = "2026-year-end-giving"
TITLE = '年底捐款前，先翻翻它的檔案——「非營利檔案 NPOFile」整理十萬個公益組織的公開紀錄'
SUMMARY = '每年 12 月是捐款旺季，也是報稅前的捐款高峰。NPOFile 把衛福部、財政部、勞動部、環境部等部會散落各處的公開資料，依統一編號整理成每個公益組織的一份檔案：收到多少捐款、錢花到哪裡、有沒有被裁罰，每個數字都附原始出處。'
BODY = '每年年底，許多人會在報稅前捐款給公益組織。但要判斷一個組織是否值得信任，資料散落在不同部會的網站：公益勸募許可與成果在衛生福利部、組織名冊在財政部、勞動違規在勞動部、污染裁處在環境部，各部會的補（捐）助則分散在季報裡。一般捐款人很難一一查找。\n\n「非營利檔案 NPOFile」（npofile.leekuen.com）把這些政府公開資料，依統一編號整理成每個組織的一份檔案，讓捐款人在捐款前花三十秒就能看懂一個組織的公開紀錄。\n\n## 三個數字\n\n- 收錄 102,093 個公益組織，其中 6,726 個有募款、補助、財報或裁罰等紀錄可查。\n- 依「資料公開到哪一級」分成銅、銀、金、鑽石四級；連續幾年都查得到財報與成果的「鑽石級」組織目前為 143 個。\n- 涵蓋社會福利、教育、文化藝術、醫療健康、環境保護、動物保護、國際援助、人權與公民八大領域。\n\n## 一份檔案看得到什麼\n\n- 收到多少捐款：公開募款、群眾集資、政府補助，近 5 年逐年列出。\n- 錢花到哪裡：每 100 元有多少用在服務、行政與募款。\n- 有沒有被裁罰：勞動、環境、勸募等公開的裁罰紀錄，依輕重分為重大、一般、輕微三級。\n- 誰捐給它：上市櫃公司重大訊息與保險業公開的捐贈情形，也可以從企業反查捐給了哪些組織。\n\n每一個數字都附上原始公告的連結，讀者可以點回政府網站查證。\n\n## 揭露層級不是評分\n\nNPOFile 的四級揭露層級只代表「資料公開得多齊全」，不評論組織做得好不好；規模較小的組織資料較少，並不代表有問題。網站也不經手任何捐款。\n\n## 不知道捐給誰？從關心的領域開始\n\n首頁的「幫我挑」從八大領域出發，優先推薦資料公開最齊、近 5 年沒有重大或一般裁罰的組織。推薦不代表網站背書，捐款人可以進一步點開每個組織的檔案自行判斷。\n\n## 給公益組織\n\n公益組織可以查看自己的資料公開到哪一級、還差哪幾項，並把層級徽章放上官網。資料有誤，可以從組織頁回報更正。'


def add_draft(apps, schema_editor):
    PressRelease = apps.get_model("press", "PressRelease")
    if not PressRelease.objects.filter(slug=SLUG).exists():
        PressRelease.objects.create(slug=SLUG, title=TITLE, summary=SUMMARY, body=BODY, status="draft")


def remove_draft(apps, schema_editor):
    apps.get_model("press", "PressRelease").objects.filter(slug=SLUG, status="draft").delete()


class Migration(migrations.Migration):
    dependencies = [("press", "0001_initial")]

    operations = [migrations.RunPython(add_draft, remove_draft)]
