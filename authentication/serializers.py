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
        read_only_fields = ["email", "phone"]
        exclude = [
            "user_permissions",
            "groups",
            "password",
            "last_login",
            "is_superuser",
            "is_staff",
            "is_active",
            "date_joined",
        ]


class LoginSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
