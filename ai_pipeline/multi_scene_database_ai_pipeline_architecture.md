# Multi-Scene Database & AI Pipeline Architecture

## 1. Updated Database Architecture

Instead of storing everything inside a single monolithic `json_output`
field, each `StorySession` row (representing a single scene within a
project) stores the extracted scene data in four distinct JSON fields,
together with an explicit `scene_number`.

### Entity relationship

``` text
Project
- id (UUID)
- owner
- title
- description
    |
    | 1:N
    v
StorySession (Scene Entity)
- id (UUID)
- project (FK -> Project)
- scene_number (Integer; e.g. 1, 2, 3...N)
- stage (CharField; PROMPT_EVAL, ENRICHED_CONTENT, JSON_GENERATION, etc.)
- enriched_content (TextField; raw narrative text of the scene)

Dedicated JSON state columns:
- environment_state (JSONField) -> EnvironmentState
- background_state  (JSONField) -> BackgroundState
- character_state   (JSONField) -> List[CharacterSceneInfo] (Canon + State)
- scene_state       (JSONField) -> SceneState (Summary + Dialogues)
    |
    | 1:N
    v
StoryMessage
- id (UUID)
- session (FK)
- role
- content
```

## 2. Updated Django Database Model (`models.py`)

Replace the `StorySession` model definition with the following
structured schema:

``` python
import uuid

from django.conf import settings
from django.db import models


class StorySession(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        FINALIZED = "finalized", "Finalized"

    class Stage(models.TextChoices):
        PROMPT_EVAL = "PROMPT_EVAL", "Prompt Evaluation"
        ENRICHED_CONTENT = "ENRICHED_CONTENT", "Enriched Content Generation"
        JSON_GENERATION = "JSON_GENERATION", "JSON Entity Extraction"
        ENHANCEMENT_HUB = "ENHANCEMENT_HUB", "Enhancement Hub"
        FINALIZED = "FINALIZED", "Finalized"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "Project",
        on_delete=models.CASCADE,
        related_name="story_sessions",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="story_sessions",
    )

    # Sequential scene order per project
    scene_number = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    stage = models.CharField(
        max_length=40,
        choices=Stage.choices,
        default=Stage.PROMPT_EVAL,
    )
    enriched_content = models.TextField(default="", blank=True)

    # Dedicated JSON columns per state type
    environment_state = models.JSONField(default=dict, blank=True)
    background_state = models.JSONField(default=dict, blank=True)
    character_state = models.JSONField(default=list, blank=True)  # List of CharacterSceneInfo dicts
    scene_state = models.JSONField(default=dict, blank=True)  # Summary + Dialogues dict

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("scene_number",)
        unique_together = (("project", "scene_number"),)

    def __str__(self):
        return f"{self.project.title} - Scene #{self.scene_number} [{self.stage}]"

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
        self.environment_state = master_json.get("environment", {})
        self.background_state = master_json.get("background", {})
        self.character_state = master_json.get("characters", [])
        self.scene_state = master_json.get("scene", {})
```

## 3. End-to-End Dataflow & Orchestration Logic

``` text
1. REACT FRONTEND
   User works on Scene #N and sends:
   POST /api/projects/<project_id>/scenes/<scene_num>/

   Payload:
   {
       "content": "User text",
       "scope": "character",
       "target_id": "char_01"
   }
        |
        v
2. DJANGO VIEW (`story_views.py`)
   - Fetches or creates StorySession for Scene #N.
   - Queries the database for Scene #(N-2) and Scene #(N-1) scene_state.summary.
   - Assembles the current master_json from DB columns:
     { environment, background, characters, scene }.
        |
        v
3. AI PIPELINE ENGINE (`main.py` / Ollama)
   - ENRICHED_CONTENT: Generates narrative using user input + last 2 scenes context.
   - JSON_GENERATION: Extracts the full TurnExtractionOutput payload.
   - ENHANCEMENT_HUB: Context-slices the targeted DB column
     (character_state, background_state, or scene_state) and performs an isolated edit call.
        |
        v
4. DATABASE PERSISTENCE (`story_views.py`)
   - Unpacks the returned master payload into separate DB JSON columns:
       session.environment_state = new_env
       session.background_state = new_bg
       session.character_state = new_chars
       session.scene_state = new_scene
   - Saves the session to the DB and returns the updated serializer object to React.
```

## 4. Multi-Scene Memory Context (Last 2 Scenes Window)

When generating narrative or initializing a new scene (for example,
Scene 3), the backend retrieves the `scene_state` column from the
previous two scenes:

``` python
def get_previous_scenes_context(project_id, current_scene_number):
    """Retrieve summaries of the last 2 completed scenes for context memory."""
    past_sessions = StorySession.objects.filter(
        project_id=project_id,
        scene_number__lt=current_scene_number,
    ).order_by("-scene_number")[:2]

    memory_context = []
    for session in reversed(past_sessions):
        scene_info = session.scene_state or {}
        memory_context.append({
            "scene_number": session.scene_number,
            "summary": scene_info.get("summary", "No summary available."),
            "characters_present": [
                character.get("canon", {}).get("name")
                for character in (session.character_state or [])
                if character.get("canon", {}).get("name")
            ],
        })

    return memory_context
```

## 5. IDE Agent Refactoring Prompt

Copy and paste the following directive into your IDE AI agent (Cursor,
Antigravity, Copilot, or Windsurf) to execute the database and pipeline
refactoring.

------------------------------------------------------------------------

# Agent Directive: Refactor DB to Separate JSON Columns per State Category & Multi-Scene Support

## Objective

Update the Django backend and AI pipeline to persist each state category
(`EnvironmentState`, `BackgroundState`, `CharacterSceneInfo`, and
`SceneState`) into dedicated JSON columns within the `StorySession`
table for every scene in a project. Build memory context loading from
the last 2 scenes.

## Task 1: Update Database Models (`backend/apps/projects/models.py`)

1.  Refactor the `StorySession` model:

    -   Change `project` from `OneToOneField` to `ForeignKey`:

        ``` python
        project = models.ForeignKey(
            Project,
            on_delete=models.CASCADE,
            related_name="story_sessions",
        )
        ```

    -   Add `scene_number = models.PositiveIntegerField(default=1)`.

    -   Replace the single `json_output` field with four dedicated JSON
        columns:

        ``` python
        environment_state = models.JSONField(default=dict, blank=True)
        background_state = models.JSONField(default=dict, blank=True)
        character_state = models.JSONField(default=list, blank=True)  # List[CharacterSceneInfo]
        scene_state = models.JSONField(default=dict, blank=True)  # SceneState (summary + dialogues)
        ```

    -   Add the following `Meta` configuration:

        ``` python
        unique_together = (("project", "scene_number"),)
        ordering = ("scene_number",)
        ```

2.  Add helper methods to `StorySession`:

    -   `assemble_master_json(self) -> dict`: Combine the four JSON
        columns into the standard `TurnExtractionOutput` dictionary
        structure.
    -   `update_from_master_json(self, master_json: dict)`: Unpack a
        `TurnExtractionOutput` dictionary into the four separate DB
        fields.

3.  Run migrations:

    ``` bash
    python manage.py makemigrations
    python manage.py migrate
    ```

## Task 2: Update Serializers (`backend/apps/projects/story_serializers.py`)

Update `StorySessionSerializer` to include: - `scene_number` -
`environment_state` - `background_state` - `character_state` -
`scene_state` - Computed property `master_json` using
`session.assemble_master_json()` for frontend compatibility.

## Task 3: Update Orchestration Views (`backend/apps/projects/story_views.py`)

1.  Update `ProjectStoryView`:
    -   Support routing by `scene_number` (defaulting to the latest
        active scene or Scene 1).

    -   Before executing `run_pipeline()`, call
        `session.assemble_master_json()` to build the input context
        payload.

    -   Query the last two scenes:

        ``` python
        past_scenes = StorySession.objects.filter(
            project=session.project,
            scene_number__lt=session.scene_number,
        ).order_by("-scene_number")[:2]
        ```

    -   Extract `scene_state.summary` from past scenes and pass it as
        `previous_scenes_context` to `run_pipeline()`.
2.  On the response from `run_pipeline()`:
    -   Call `session.update_from_master_json(new_json_output)` to
        update `environment_state`, `background_state`,
        `character_state`, and `scene_state`.
    -   Save the session using `session.save()`.

## Task 4: AI Pipeline Context Slicing Updates (`ai_pipeline/`)

1.  Ensure targeted edits update the correct sub-column:
    -   **Scope `"character"`**: Modify the entry in `character_state`
        matching `target_id`.
    -   **Scope `"background"`**: Modify `background_state` and
        `environment_state`.
    -   **Scope `"scene"`**: Modify `scene_state`.
2.  Ensure story draft revisions in `ENRICHED_CONTENT` use
    `previous_scenes_context` so plot progression remains continuous
    across scene numbers.

## Verification & Testing

1.  Create Scene 1, finalize the draft, and extract JSON. Verify that
    `environment_state`, `background_state`, `character_state`, and
    `scene_state` columns are populated in PostgreSQL / SQLite.
2.  Create Scene 2. Verify logs confirm that Scene 1's
    `scene_state.summary` is loaded and passed to Ollama as
    previous-scene memory context.
3.  Edit a character in Scene 2. Verify that only the `character_state`
    column is updated while `background_state` remains unchanged.
