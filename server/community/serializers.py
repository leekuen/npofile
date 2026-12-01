from django.contrib.auth import get_user_model, password_validation
from django.db import transaction
from rest_framework import serializers

from orgs.models import Organization

from .models import Comment, DataReport, DonationSubmission, DonorProfile, OrgSubmission
from .page_path import safe_page_path

User = get_user_model()
BODY_MAX = 1000


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=150)
    display_name = serializers.CharField(max_length=50, trim_whitespace=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("這個 Email 已經註冊過了")
        return value

    def validate(self, attrs):
        user = User(username=attrs["email"], email=attrs["email"])
        try:
            password_validation.validate_password(attrs["password"], user)
        except Exception as exc:  # django ValidationError → 欄位錯誤
            raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))})
        return attrs

    @transaction.atomic
    def create(self, data):
        user = User.objects.create_user(username=data["email"], email=data["email"], password=data["password"])
        DonorProfile.objects.create(user=user, display_name=data["display_name"])
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(trim_whitespace=False)


def me_payload(user) -> dict:
    profile = getattr(user, "donor_profile", None)
    return {
        "email": user.email,
        "display_name": profile.display_name if profile else user.get_username(),
        "is_staff": user.is_staff,
    }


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
