import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class Project(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="projects")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    cover_image = models.FileField(upload_to="project_covers/", blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("owner", "is_deleted")),
            models.Index(fields=("status", "is_deleted")),
        ]

    def soft_delete(self):
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=("is_deleted", "deleted_at", "updated_at"))

    def __str__(self):
        return self.title


class StorySession(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        FINALIZED = "finalized", "Finalized"

    class Stage(models.TextChoices):
        PROMPT_EVAL = "PROMPT_EVAL", "Prompt Evaluation"
        ENRICHED_CONTENT = "ENRICHED_CONTENT", "Enriched Content Generation"
        JSON_GENERATION = "JSON_GENERATION", "JSON Entity Extraction"
        CHARACTER_ENHANCEMENT = "CHARACTER_ENHANCEMENT", "Character Enhancement"
        BACKGROUND_ENHANCEMENT = "BACKGROUND_ENHANCEMENT", "Background Enhancement"
        SCENE_DIALOGUE_ENHANCEMENT = "SCENE_DIALOGUE_ENHANCEMENT", "Scene & Dialogue Enhancement"
        FINALIZED = "FINALIZED", "Finalized"

    # Stage transition lookup matrix to validate workflow progress
    ALLOWED_TRANSITIONS = {
        Stage.PROMPT_EVAL: [Stage.PROMPT_EVAL, Stage.ENRICHED_CONTENT],
        Stage.ENRICHED_CONTENT: [Stage.ENRICHED_CONTENT, Stage.JSON_GENERATION],
        Stage.JSON_GENERATION: [Stage.CHARACTER_ENHANCEMENT],
        Stage.CHARACTER_ENHANCEMENT: [Stage.CHARACTER_ENHANCEMENT, Stage.BACKGROUND_ENHANCEMENT],
        Stage.BACKGROUND_ENHANCEMENT: [Stage.BACKGROUND_ENHANCEMENT, Stage.SCENE_DIALOGUE_ENHANCEMENT],
        Stage.SCENE_DIALOGUE_ENHANCEMENT: [Stage.SCENE_DIALOGUE_ENHANCEMENT, Stage.FINALIZED],
        Stage.FINALIZED: [],
    }

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="story_sessions")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_sessions")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    # Sequential scene order per project (Scene 1, 2, 3 ... N)
    scene_number = models.PositiveIntegerField(default=1)

    # State tracking & content persistence fields
    stage = models.CharField(max_length=40, choices=Stage.choices, default=Stage.PROMPT_EVAL)
    enriched_content = models.TextField(default="", blank=True)

    # Dedicated JSON columns per state category (one scene row = one scene)
    environment_state = models.JSONField(default=dict, blank=True)
    background_state = models.JSONField(default=dict, blank=True)
    character_state = models.JSONField(default=list, blank=True)  # List[CharacterSceneInfo]
    scene_state = models.JSONField(default=dict, blank=True)  # SceneState (summary + dialogues)

    # Pipeline bookkeeping only (narrative version, manual overrides, ...).
    # The structured scene state lives in the four columns above.
    json_output = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("scene_number",)
        unique_together = (("project", "scene_number"),)

    def transition_to(self, new_stage: str):
        if new_stage not in self.ALLOWED_TRANSITIONS.get(self.stage, []):
            raise ValueError(f"Invalid state transition from '{self.stage}' to '{new_stage}'")
        self.stage = new_stage

    def assemble_master_json(self) -> dict:
        """Assemble the separate columns into the full TurnExtractionOutput format."""
        return {
            "environment": self.environment_state or {},
            "background": self.background_state or {},
            "characters": self.character_state or [],
            "scene": self.scene_state or {"summary": "", "dialogues": []},
        }

    def update_from_master_json(self, master_json: dict):
        """Unpack a TurnExtractionOutput dictionary into the separate DB columns."""
        if not isinstance(master_json, dict):
            return
        self.environment_state = master_json.get("environment", {}) or {}
        self.background_state = master_json.get("background", {}) or {}
        self.character_state = master_json.get("characters", []) or []
        self.scene_state = master_json.get("scene", {}) or {}

    def has_scene_data(self) -> bool:
        """True once the dedicated state columns hold an extracted scene."""
        return bool(
            self.environment_state
            or self.background_state
            or self.character_state
            or (isinstance(self.scene_state, dict) and self.scene_state)
        )

    def __str__(self):
        return f"{self.project.title} - Scene #{self.scene_number} [{self.stage}]"


class StoryMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        ASSISTANT = "assistant", "Assistant"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(StorySession, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=("session", "created_at"))]

    def __str__(self):
        return f"{self.role}: {self.content[:40]}"