from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import serializers

from weather.exceptions import WeatherAPIError


class HistoryQuerySerializer(serializers.Serializer):
    city_id = serializers.UUIDField(required=True)
    from_time = serializers.DateTimeField(source="from", required=False)
    to = serializers.DateTimeField(required=False)
    ordering = serializers.ChoiceField(choices=["timestamp", "-timestamp"], default="-timestamp")
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20)

    def validate(self, attrs):
        end = attrs.get("to", timezone.now())
        start = attrs.get("from", end - timedelta(hours=24))
        if start > end:
            raise serializers.ValidationError({"from": "Must be before or equal to 'to'."})
        maximum = self.context.get("max_days", settings.MAX_HISTORY_RANGE_DAYS)
        if end - start > timedelta(days=maximum):
            raise WeatherAPIError(
                "range_limit_exceeded",
                "The requested date range exceeds the configured limit.",
                details={"maximum_days": maximum},
            )
        attrs["from"], attrs["to"] = start, end
        return attrs


class DashboardQuerySerializer(serializers.Serializer):
    city_id = serializers.ListField(child=serializers.UUIDField(), min_length=2, max_length=2)
    from_time = serializers.DateTimeField(source="from", required=False)
    to = serializers.DateTimeField(required=False)
    interval = serializers.ChoiceField(choices=["raw", "hour"], default="raw")

    def validate_city_id(self, value):
        if value[0] == value[1]:
            raise serializers.ValidationError("Two distinct cities are required.")
        return value

    def validate(self, attrs):
        history_data = {"city_id": attrs["city_id"][0]}
        if attrs.get("from") is not None:
            history_data["from_time"] = attrs["from"]
        if attrs.get("to") is not None:
            history_data["to"] = attrs["to"]
        validated = HistoryQuerySerializer(data=history_data)
        validated.is_valid(raise_exception=True)
        attrs["from"], attrs["to"] = (
            validated.validated_data["from"],
            validated.validated_data["to"],
        )
        return attrs


class RefreshSerializer(serializers.Serializer):
    city_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=2)

    def validate_city_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("City IDs must be distinct.")
        return value


class MonitorSerializer(RefreshSerializer):
    pass


class CityResolveSerializer(serializers.Serializer):
    candidate_token = serializers.CharField(min_length=20, max_length=2048, trim_whitespace=True)
