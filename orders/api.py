"""Small JSON API (Django REST Framework) used for status polling and shop comparison."""
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response

from shops.models import Shop

from .models import PrintOrder


class OrderStatusSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display")

    class Meta:
        model = PrintOrder
        fields = ["order_number", "status", "status_display", "final_total", "updated_at"]


class ShopSerializer(serializers.ModelSerializer):
    pending_orders = serializers.SerializerMethodField()
    approx_turnaround_minutes = serializers.SerializerMethodField()
    accepting_orders = serializers.BooleanField(source="can_take_orders")

    class Meta:
        model = Shop
        fields = ["id", "name", "location", "hours_display", "accepting_orders", "pending_orders",
                  "approx_turnaround_minutes"]

    def get_pending_orders(self, obj):
        return obj.pending_order_count()

    def get_approx_turnaround_minutes(self, obj):
        return obj.approx_turnaround_minutes()


@api_view(["GET"])
def order_status(request, number):
    user = request.user
    qs = PrintOrder.objects.exclude(status=PrintOrder.Status.DRAFT)
    if user.is_student:
        qs = qs.filter(student=user)
    elif user.is_shopkeeper and user.shop:
        qs = qs.filter(shop=user.shop)
    elif not user.is_campus_admin:
        qs = qs.none()
    return Response(OrderStatusSerializer(get_object_or_404(qs, order_number=number)).data)


@api_view(["GET"])
def shop_list(request):
    shops = Shop.objects.visible().select_related("pricing")
    return Response(ShopSerializer(shops, many=True).data)
