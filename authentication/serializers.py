from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from authentication.models import User


class UserSerializer(serializers.ModelSerializer):
    username = serializers.CharField(
        required=False,
        validators=[
            UniqueValidator(
                queryset=User.objects.all(),
            )
        ],
    )

    is_admin = serializers.SerializerMethodField(
        read_only=True,
        allow_null=True,
        required=False,
    )

    def get_is_admin(self, obj) -> bool | None:
        return obj.is_staff or obj.is_superuser

    class Meta:
        model = User
        read_only_fields = ["email", "phone", "referral_code"]
        exclude = [
            "user_permissions",
            "groups",
            "polymorphic_ctype",
            "password",
            "last_login",
            "is_superuser",
            "is_staff",
            "is_active",
            "verification_code",
            "date_joined",
        ]


class LoginSerializer(serializers.Serializer):
    user_id = serializers.CharField(read_only=True)
    phone = serializers.CharField(write_only=True)

    def validate_phone(self, value: str):
        if not value.startswith("09"):
            raise serializers.ValidationError("Invalid phone number")
        return value
