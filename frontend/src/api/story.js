import apiClient from './client'

export const getStorySession = (projectId) => apiClient.get(`/projects/${projectId}/story/`)

// `context` carries the enhancement-hub markers
// (`{ scope: 'character' | 'background' | 'scene', target_id: 'char_02' }`).
// They are optional: without them the backend routes the turn itself.
export const sendStoryMessage = (projectId, content, context = {}) =>
  apiClient.post(`/projects/${projectId}/story/`, {
    content,
    ...(context.scope ? { scope: context.scope } : {}),
    ...(context.target_id ? { target_id: context.target_id } : {}),
  })

export const finalizeStory = (projectId) => apiClient.post(`/projects/${projectId}/story/finalize/`)

// --- Multi-scene endpoints --------------------------------------------------
// A project holds many scene sessions; each one is its own chat workspace.

export const listScenes = (projectId) => apiClient.get(`/projects/${projectId}/scenes/`)

// Also used to lazily create Scene 1 when the project has no scenes yet.
export const getScene = (projectId, sceneNumber) =>
  apiClient.get(`/projects/${projectId}/scenes/${sceneNumber}/`)

export const createScene = (projectId) => apiClient.post(`/projects/${projectId}/scenes/`)

export const sendSceneMessage = (projectId, sceneNumber, content, context = {}) =>
  apiClient.post(`/projects/${projectId}/scenes/${sceneNumber}/chat/`, {
    content,
    ...(context.scope ? { scope: context.scope } : {}),
    ...(context.target_id ? { target_id: context.target_id } : {}),
  })

export const finalizeScene = (projectId, sceneNumber) =>
  apiClient.post(`/projects/${projectId}/scenes/${sceneNumber}/finalize/`)
