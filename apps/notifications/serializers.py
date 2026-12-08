from rest_framework import serializers
from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'user', 'title', 'message', 'type', 'is_read', 'action_url', 'created_at', 'read_at']

    def validate_user(self, value):
        # Admins can only notify people in their own shop
        request = self.context.get('request')
        if request and value.vendor_id != request.user.vendor_id:
            raise serializers.ValidationError(f'Invalid pk "{value.pk}" - object does not exist.')
        return value
