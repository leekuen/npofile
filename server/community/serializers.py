from rest_framework import serializers

from orgs.models import Organization

from .models import Comment, DataReport, DonationSubmission, OrgSubmission
from .page_path import safe_page_path

BODY_MAX = 1000


DISPLAY_NAME_MAX = 30


def me_payload(user, request=None) -> dict:
    """只給本人看的帳號資料（auth/me 與登入回應）；Google sub 永遠不出現。"""
    profile = getattr(user, "donor_profile", None)
    payload = {
        "email": user.email,
        # 管理員沒有捐款人資料：頁首照舊顯示帳號名稱；捐款人還沒設名字時是空字串（needs_display_name）
        "display_name": profile.display_name if profile else (user.get_username() if user.is_staff else ""),
        "is_staff": user.is_staff,
        "google": hasattr(user, "google_account"),
        "needs_display_name": profile is None and not user.is_staff,
        "suggested_name": "",
        # 頁首「我的申請」只在送過申請收錄時出現（LK-223）
        "has_org_applications": user.org_applications.exists(),
    }
    if payload["needs_display_name"] and request is not None:
        # 第一次登入時預填 Google 名字：只放在 session，不存進資料庫
        payload["suggested_name"] = request.session.get("google_name", "")[:DISPLAY_NAME_MAX]
    return payload


class DisplayNameSerializer(serializers.Serializer):
    display_name = serializers.CharField(max_length=DISPLAY_NAME_MAX, trim_whitespace=True)


class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    is_mine = serializers.SerializerMethodField()
    reject_reason = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ("id", "author_name", "body", "status", "status_label", "reject_reason", "created_at", "is_mine")
        read_only_fields = ("id", "status", "created_at")

    def _is_mine(self, obj) -> bool:
        user = self.context["request"].user
        return user.is_authenticated and obj.author_id == user.id

    def get_is_mine(self, obj):
        return self._is_mine(obj)

    def get_reject_reason(self, obj):
        return obj.reject_reason if self._is_mine(obj) and obj.status == Comment.Status.REJECTED else ""

    def validate_body(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("留言內容不能是空白")
        if len(value) > BODY_MAX:
            raise serializers.ValidationError(f"留言最多 {BODY_MAX} 字")
        return value


class DataReportSerializer(serializers.ModelSerializer):
    ubn = serializers.CharField(required=False, allow_blank=True, max_length=8, write_only=True)
    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # 機器人陷阱，畫面上藏起來

    class Meta:
        model = DataReport
        fields = ["ubn", "page_url", "kind", "message", "contact", "website"]
        extra_kwargs = {
            "message": {"error_messages": {"blank": "請寫一下哪裡有問題", "required": "請寫一下哪裡有問題"}},
        }

    def validate_message(self, value):
        value = value.strip()
        if len(value) < 5:
            raise serializers.ValidationError("請多寫幾個字，讓我們找得到是哪一筆")
        return value

    def validate_page_url(self, value):
        # 只收站內路徑；不合格改存空白，回報本身照收（LK-154）
        return safe_page_path(value)

    def create(self, data):
        ubn = data.pop("ubn", "")
        data["organization"] = Organization.objects.filter(ubn=ubn).first() if ubn else None
        return super().create(data)


class OrgSubmissionSerializer(serializers.ModelSerializer):
    """組織在工具包貼的報告網址（LK-106）。年度只收近 5 年到今年（跟本站收的報告範圍一樣）。"""

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # 機器人陷阱

    class Meta:
        model = OrgSubmission
        fields = ["url", "kind", "year", "note", "contact", "website"]
        extra_kwargs = {
            "url": {"error_messages": {"invalid": "請貼完整的網址（http:// 或 https:// 開頭）",
                                       "blank": "請貼上網址", "required": "請貼上網址"}},
        }

    def validate_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("請貼完整的網址（http:// 或 https:// 開頭）")
        return value.strip()

    def validate_year(self, value):
        from orgs import period

        latest = period.today().year - 1911
        if not period.since_roc_year() <= value <= latest:
            raise serializers.ValidationError(f"年度請選 {period.since_roc_year()}～{latest} 年")
        return value

    def validate_contact(self, value):
        value = value.strip()
        if value:
            serializers.EmailField().run_validation(value)
        return value


def _ubn(value: str) -> str:
    value = (value or "").strip()
    if value and not (len(value) == 8 and value.isdigit()):
        raise serializers.ValidationError("統一編號是 8 位數字；不知道可以不填")
    return value


class DonationSubmissionSerializer(serializers.ModelSerializer):
    """捐款方或受贈方提供的一筆捐贈（LK-149）。年度只收近 5 年到今年；一定要附公開佐證網址、聯絡 Email、勾同意公開。"""

    website = serializers.CharField(required=False, allow_blank=True, write_only=True)  # 機器人陷阱
    consent = serializers.BooleanField(write_only=True)

    class Meta:
        model = DonationSubmission
        fields = ["role", "donor_name", "donor_ubn", "recipient_name", "recipient_ubn", "year", "amount", "form",
                  "evidence_url", "note", "contact", "consent", "website"]
        extra_kwargs = {
            "role": {"error_messages": {"invalid_choice": "請選你是捐款方還是受贈方", "required": "請選你是捐款方還是受贈方"}},
            "donor_name": {"error_messages": {"blank": "請填捐款方名稱", "required": "請填捐款方名稱"}},
            "recipient_name": {"error_messages": {"blank": "請填受贈組織名稱", "required": "請填受贈組織名稱"}},
            "evidence_url": {"error_messages": {"invalid": "請貼完整的網址（http:// 或 https:// 開頭）",
                                                "blank": "請貼上佐證網址", "required": "請貼上佐證網址"}},
            "contact": {"error_messages": {"invalid": "Email 格式不對", "blank": "請留聯絡 Email", "required": "請留聯絡 Email"}},
        }

    def validate_donor_name(self, value):
        return value.strip()

    def validate_recipient_name(self, value):
        return value.strip()

    def validate_donor_ubn(self, value):
        return _ubn(value)

    def validate_recipient_ubn(self, value):
        return _ubn(value)

    def validate_year(self, value):
        from orgs import period

        latest = period.today().year - 1911
        if not period.since_roc_year() <= value <= latest:
            raise serializers.ValidationError(f"本站只收近 5 年：年度請選 {period.since_roc_year()}～{latest} 年")
        return value

    def validate_amount(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError("金額要大於 0；金額沒公開就留空")
        return value

    def validate_evidence_url(self, value):
        if not value.lower().startswith(("http://", "https://")):
            raise serializers.ValidationError("請貼完整的網址（http:// 或 https:// 開頭）")
        return value.strip()

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("請勾選確認你是該單位人員、資料可以公開")
        return value

    def create(self, data):
        data.pop("consent", None)
        if data.get("recipient_ubn"):
            data["organization"] = Organization.objects.filter(ubn=data["recipient_ubn"]).first()
        return super().create(data)


class OrgClaimSerializer(serializers.Serializer):
    """組織認領申請（LK-193）：只收姓名與單位信箱。"""

    name = serializers.CharField(min_length=1, max_length=30, trim_whitespace=True,
                                 error_messages={"blank": "請填姓名", "max_length": "姓名最多 30 字"})
    email = serializers.EmailField(max_length=254, error_messages={"invalid": "信箱格式不對", "blank": "請填單位信箱"})

    def validate_email(self, value):
        return value.strip().lower()
