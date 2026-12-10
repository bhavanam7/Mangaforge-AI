from rest_framework import serializers

from .models import StoryMessage, StorySession


class StoryMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoryMessage
        fields = ("id", "role", "content", "created_at")
        read_only_fields = ("id", "role", "created_at")


class StorySessionSerializer(serializers.ModelSerializer):
    messages = StoryMessageSerializer(many=True, read_only=True)
    master_json = serializers.SerializerMethodField()

    class Meta:
        model = StorySession
        fields = (
            "id",
            "project",
            "scene_number",
            "status",
            "stage",
            "enriched_content",
            "environment_state",
            "background_state",
            "character_state",
            "scene_state",
            "master_json",
            "created_at",
            "updated_at",
            "messages",
        )
        read_only_fields = fields

    def get_master_json(self, obj):
        """Frontend-compatible view of the four dedicated state columns."""
        return obj.assemble_master_json()
