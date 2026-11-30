from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response


class TransferView(viewsets.GenericViewSet):
    def create(self, request):
        return Response()


class WebhookView(viewsets.GenericViewSet):
    @action(detail=False, methods=["post"])
    def deposit(self, request):
        return Response()


class WithdrawalView(viewsets.GenericViewSet):
    def create(self, request):
        return Response()
