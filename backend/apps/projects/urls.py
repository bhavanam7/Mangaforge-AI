from django.urls import path

from .views import ProjectViewSet
from .story_views import (
    FinalizeSceneView,
    FinalizeStoryView,
    ProjectStoryView,
    SceneChatView,
    SceneCollectionView,
    SceneDetailView,
)

project_list = ProjectViewSet.as_view({"get": "list", "post": "create"})
project_detail = ProjectViewSet.as_view({"get": "retrieve", "put": "update", "patch": "partial_update", "delete": "destroy"})

urlpatterns = [
    path("", project_list, name="project-list"),
    path("<uuid:pk>/", project_detail, name="project-detail"),
    path("<uuid:project_id>/story/", ProjectStoryView.as_view(), name="project-story"),
    path("<uuid:project_id>/story/finalize/", FinalizeStoryView.as_view(), name="finalize-story"),
    path("<uuid:project_id>/scenes/", SceneCollectionView.as_view(), name="scene-list-create"),
    path("<uuid:project_id>/scenes/<int:scene_number>/", SceneDetailView.as_view(), name="scene-detail"),
    # Alias used by the multi-scene chat UI (same handler as a scene POST).
    path(
        "<uuid:project_id>/scenes/<int:scene_number>/chat/",
        SceneChatView.as_view(),
        name="scene-chat",
    ),
    path("<uuid:project_id>/scenes/<int:scene_number>/finalize/", FinalizeSceneView.as_view(), name="scene-finalize"),
]
