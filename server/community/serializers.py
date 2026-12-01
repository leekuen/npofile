from django.contrib.auth import get_user_model, password_validation
from django.db import transaction
from rest_framework import serializers

from orgs.models import Organization

from .models import Comment, DataReport, DonorProfile, OrgSubmission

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
