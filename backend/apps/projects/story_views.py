import sys
from pathlib import Path

from django.db.models import Max
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Project, StoryMessage, StorySession
from .story_serializers import StoryMessageSerializer, StorySessionSerializer

# # Add ai_pipeline directory to sys.path if not already present
# AI_PIPELINE_PATH = Path("/home/cis/Desktop/Swayam/Projects/Manga/Mangaforge-AI/ai_pipeline")
# if str(AI_PIPELINE_PATH) not in sys.path:
#     sys.path.append(str(AI_PIPELINE_PATH))

# Add project root (Mangaforge-AI) to sys.path
# Add Mangaforge-AI (parent of ai_pipeline) to sys.path
CURRENT_FILE = Path(__file__).resolve()
PROJECT_ROOT = CURRENT_FILE.parents[3]

# Dynamically locate ai_pipeline
AI_PIPELINE_DIR = PROJECT_ROOT / "ai_pipeline"

# Validate the directory and main.py
if not AI_PIPELINE_DIR.is_dir():
    raise FileNotFoundError(
        f"AI pipeline directory not found: {AI_PIPELINE_DIR}"
    )

MAIN_FILE = AI_PIPELINE_DIR / "main.py"

if not MAIN_FILE.is_file():
    raise FileNotFoundError(
        f"main.py not found inside AI pipeline: {MAIN_FILE}"
    )

# Add the directory to Python import paths
pipeline_path = str(AI_PIPELINE_DIR)

if pipeline_path not in sys.path:
    sys.path.insert(0, pipeline_path)

try:
    # pyrefly: ignore[missing-import]
    from main import run_pipeline
except ImportError as e:
    raise ImportError(
        f"Failed to import run_pipeline from {MAIN_FILE}. "
        f"Original error: {e}"
    ) from e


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


def _pipeline_input_state(session):
    """Build the `json_output` handed to the pipeline.

    The four dedicated columns are the source of truth for the structured scene
    state; `json_output` only carries the pipeline's own bookkeeping between
    turns. When the columns hold an extracted scene it is assembled back into
    the `master_json` key the orchestrator reads.
    """
    state = dict(session.json_output) if isinstance(session.json_output, dict) else {}
    if session.has_scene_data():
        state["master_json"] = session.assemble_master_json()
    return state


def _persist_pipeline_result(session, new_stage, new_enriched_content, new_state):
    """Store the turn and unpack the extracted master JSON into the state columns."""
    session.stage = new_stage
    session.enriched_content = new_enriched_content or ""
    if isinstance(new_state, dict):
        session.json_output = new_state
        master = new_state.get("master_json")
        if isinstance(master, dict) and master:
            session.update_from_master_json(master)
    session.save()


def _request_scope(request):
    """Read the optional enhancement-hub context markers from the payload.

    The React chat box sends `{ content, scope, target_id }` once the session is
    in the enhancement hub (see
    `ai_pipeline/dynamic_multi_entity_enhancement_workflow.md`, Section 2).
    `scope` is restricted to the values the orchestrator understands so a
    malformed payload falls back to the pipeline's own intent routing.
    """
    scope = request.data.get("scope")
    if isinstance(scope, str):
        scope = scope.strip().lower()
    else:
        scope = None
    if scope not in ("character", "background", "scene", "story", "auto"):
        scope = None

    target_id = request.data.get("target_id")
    if target_id is not None and not isinstance(target_id, (str, int)):
        target_id = None
    elif target_id is not None:
        target_id = str(target_id).strip() or None

    return scope, target_id


class StorySceneMixin:
    """Scene lookup shared by the story endpoints."""

    permission_classes = [IsAuthenticated]

    def get_project(self, request, project_id):
        return get_object_or_404(Project, id=project_id, owner=request.user, is_deleted=False)

    def latest_session(self, project, owner):
        return (
            StorySession.objects.filter(project=project, owner=owner)
            .order_by("-scene_number")
            .first()
        )

    def get_or_create_session(self, request, project_id, scene_number=None):
        project = self.get_project(request, project_id)
        if scene_number is None:
            session = self.latest_session(project, request.user)
            if session is None:
                session = StorySession.objects.create(
                    project=project,
                    owner=request.user,
                    scene_number=1,
                )
        else:
            session, _ = StorySession.objects.get_or_create(
                project=project,
                scene_number=scene_number,
                defaults={"owner": request.user},
            )

        # Scene 1 keeps the original behaviour of seeding the chat with the
        # project premise; later scenes get their own opening prompt.
        if (
            session.scene_number == 1
            and project.description
            and not session.messages.exists()
        ):
            StoryMessage.objects.create(
                session=session,
                role=StoryMessage.Role.USER,
                content=project.description,
            )
        return session


class ProjectStoryView(StorySceneMixin, APIView):
    """Story endpoint without an explicit scene number: resolves to the latest scene."""

    def get(self, request, project_id):
        session = self.get_or_create_session(request, project_id)
        return Response(StorySessionSerializer(session).data)

    def post(self, request, project_id):
        session = self.get_or_create_session(request, project_id)
        return _handle_story_post(request, session)


class SceneDetailView(StorySceneMixin, APIView):
    """`/projects/<id>/scenes/<scene_number>/` — read or advance one scene."""

    def get(self, request, project_id, scene_number):
        session = self.get_or_create_session(request, project_id, scene_number)
        return Response(StorySessionSerializer(session).data)

    def post(self, request, project_id, scene_number):
        session = self.get_or_create_session(request, project_id, scene_number)
        return _handle_story_post(request, session)


class SceneChatView(SceneDetailView):
    """`/projects/<id>/scenes/<scene_number>/chat/` — chat alias for a scene POST."""

    http_method_names = ["post"]


class SceneCollectionView(StorySceneMixin, APIView):
    """`/projects/<id>/scenes/` — list scenes or start the next one."""

    def get(self, request, project_id):
        project = self.get_project(request, project_id)
        sessions = StorySession.objects.filter(project=project, owner=request.user)
        return Response(StorySessionSerializer(sessions, many=True).data)

    def post(self, request, project_id):
        project = self.get_project(request, project_id)
        highest = StorySession.objects.filter(project=project).aggregate(
            max_scene=Max("scene_number")
        )["max_scene"] or 0
        session = StorySession.objects.create(
            project=project,
            owner=request.user,
            scene_number=highest + 1,
        )
        return Response(StorySessionSerializer(session).data, status=status.HTTP_201_CREATED)


def _handle_story_post(request, session):
    if session.status == StorySession.Status.FINALIZED:
        return Response({"detail": "This story session is finalized."}, status=status.HTTP_400_BAD_REQUEST)

    user_action = request.data.get("action", "chat")  # e.g., "chat" or "finalize_stage"
    user_scope, target_id = _request_scope(request)
    raw_content = request.data.get("content")
    user_content = raw_content.strip() if isinstance(raw_content, str) else ""

    # An enhancement-hub entity selection may arrive without text: the user
    # only clicked an entity to load its summary. Every other turn still
    # needs a message, so keep the serializer's validation for those.
    if not user_content and not (user_scope and target_id):
        serializer = StoryMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user_content = serializer.validated_data["content"]

    print(f"\n[CHATBOT RECEIVE] Scene {session.scene_number} | Stage: {session.stage} - User: {user_content}\n", flush=True)

    # 1. Save incoming user message (empty for a bare entity selection)
    if user_content:
        StoryMessage.objects.create(
            session=session,
            role=StoryMessage.Role.USER,
            content=user_content
        )

    # 2. Invoke AI Pipeline with the assembled scene state and the last two
    #    scene summaries as cross-scene memory.
    ai_reply, new_stage, new_enriched_content, new_json_output = run_pipeline(
        user_content=user_content,
        stage=session.stage,
        enriched_content=session.enriched_content,
        json_output=_pipeline_input_state(session),
        action=user_action,
        scope=user_scope,
        target_id=target_id,
        previous_scenes_context=get_previous_scenes_context(
            session.project_id, session.scene_number
        ),
    )

    # 3. Save AI Assistant response
    StoryMessage.objects.create(
        session=session,
        role=StoryMessage.Role.ASSISTANT,
        content=ai_reply
    )

    # 4. Save stage/narrative plus the four dedicated state columns
    _persist_pipeline_result(session, new_stage, new_enriched_content, new_json_output)

    # 5. Return updated session data to sync with frontend
    return Response(StorySessionSerializer(session).data, status=status.HTTP_201_CREATED)


class FinalizeStoryView(StorySceneMixin, APIView):
    def post(self, request, project_id):
        session = self.get_or_create_session(request, project_id)
        return _finalize_session(session)


class FinalizeSceneView(StorySceneMixin, APIView):
    """`/projects/<id>/scenes/<scene_number>/finalize/`"""

    def post(self, request, project_id, scene_number):
        session = self.get_or_create_session(request, project_id, scene_number)
        return _finalize_session(session)


def _finalize_session(session):
    # Finalising the draft is a pipeline step (Phase 3 extraction), not a flag
    # flip: the master JSON has to be rebuilt from the *current*
    # enriched_content, otherwise the structured state keeps describing the
    # previous revision of the story. The session stays ACTIVE so the user can
    # keep working in the Phase 4 enhancement hub afterwards.
    if session.stage != StorySession.Stage.ENRICHED_CONTENT:
        return Response(StorySessionSerializer(session).data)

    print(f"\n[FINALIZE] Scene {session.scene_number} | Stage: {session.stage}\n", flush=True)

    ai_reply, new_stage, new_enriched_content, new_json_output = run_pipeline(
        user_content="finalize story draft",
        stage=session.stage,
        enriched_content=session.enriched_content,
        json_output=_pipeline_input_state(session),
        action="finalize_stage",
        scope=None,
        target_id=None,
        previous_scenes_context=get_previous_scenes_context(
            session.project_id, session.scene_number
        ),
    )

    StoryMessage.objects.create(
        session=session,
        role=StoryMessage.Role.ASSISTANT,
        content=ai_reply,
    )

    _persist_pipeline_result(session, new_stage, new_enriched_content, new_json_output)

    return Response(StorySessionSerializer(session).data)
