import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import AppShell from '../components/AppShell'
import { ErrorState, LoadingState } from '../components/PageState'
import { getProject } from '../api/projects'
import {
  createScene,
  finalizeScene,
  getScene,
  listScenes,
  sendSceneMessage,
} from '../api/story'

// Stages where the structured scene state exists and the hub is usable.
const HUB_STAGES = [
  'JSON_GENERATION',
  'ENHANCEMENT_HUB',
  'CHARACTER_ENHANCEMENT',
  'BACKGROUND_ENHANCEMENT',
  'SCENE_DIALOGUE_ENHANCEMENT',
]

const stageLabel = (stage) => (stage || 'PROMPT_EVAL').replaceAll('_', ' ').toLowerCase()

const emptyState = {
  loading: true,
  sceneLoading: false,
  sending: false,
  creating: false,
  error: '',
}

export default function StoryChatPage() {
  const { id } = useParams()
  const [project, setProject] = useState(null)
  const [scenes, setScenes] = useState([])
  const [activeSceneNum, setActiveSceneNum] = useState(1)
  const [sessionData, setSessionData] = useState(null)
  const [messages, setMessages] = useState([])
  const [activeScope, setActiveScope] = useState('auto')
  const [targetId, setTargetId] = useState(null)
  const [message, setMessage] = useState('')
  const [state, setState] = useState(emptyState)

  const patchScene = useCallback((sceneNumber, patch) => {
    setScenes((current) =>
      current.map((scene) =>
        scene.scene_number === sceneNumber ? { ...scene, ...patch } : scene,
      ),
    )
  }, [])

  const loadScene = useCallback(
    async (sceneNumber) => {
      setState((current) => ({ ...current, sceneLoading: true, error: '' }))
      try {
        const response = await getScene(id, sceneNumber)
        setActiveSceneNum(response.data.scene_number)
        setSessionData(response.data)
        setMessages(response.data.messages || [])
        setActiveScope('auto')
        setTargetId(null)
        patchScene(response.data.scene_number, {
          id: response.data.id,
          stage: response.data.stage,
          status: response.data.status,
        })
      } catch {
        setState((current) => ({ ...current, error: 'Unable to load that scene.' }))
      } finally {
        setState((current) => ({ ...current, sceneLoading: false }))
      }
    },
    [id, patchScene],
  )

  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const [projectResponse, scenesResponse] = await Promise.all([
          getProject(id),
          listScenes(id),
        ])
        if (cancelled) return
        setProject(projectResponse.data)

        let list = scenesResponse.data || []
        if (!list.length) {
          // Lazily create Scene 1 so a fresh project has a workspace.
          const first = await getScene(id, 1)
          list = [first.data]
        }
        if (cancelled) return
        setScenes(list)
        const latest = list.reduce(
          (highest, scene) => Math.max(highest, scene.scene_number),
          1,
        )
        await loadScene(latest)
      } catch {
        if (!cancelled) {
          setState({ ...emptyState, loading: false, error: 'Unable to load the story workspace.' })
        }
        return
      }
      if (!cancelled) setState((current) => ({ ...current, loading: false }))
    }
    load()
    return () => {
      cancelled = true
    }
  }, [id, loadScene])

  const characters = useMemo(
    () =>
      (sessionData?.character_state || [])
        .map((entry) => ({
          id: entry?.canon?.id,
          name: entry?.canon?.name || entry?.canon?.id,
        }))
        .filter((entry) => entry.id),
    [sessionData],
  )

  const isHub = HUB_STAGES.includes(sessionData?.stage)
  const isFinalized =
    sessionData?.status === 'finalized' || sessionData?.stage === 'FINALIZED'
  const editingLabel =
    activeScope === 'character'
      ? `Character (${characters.find((entry) => entry.id === targetId)?.name || targetId})`
      : activeScope === 'background'
        ? 'Background'
        : activeScope === 'scene'
          ? 'Scene'
          : ''

  const selectScope = (scope, characterId = null) => {
    setActiveScope(scope)
    setTargetId(characterId)
  }

  const addScene = async () => {
    if (state.creating) return
    setState((current) => ({ ...current, creating: true, error: '' }))
    try {
      const response = await createScene(id)
      setScenes((current) => [...current, response.data])
      await loadScene(response.data.scene_number)
    } catch {
      setState((current) => ({ ...current, error: 'Unable to create a new scene.' }))
    } finally {
      setState((current) => ({ ...current, creating: false }))
    }
  }

  const send = async (event) => {
    event.preventDefault()
    const content = message.trim()
    if (!content || state.sending || isFinalized) return
    setState((current) => ({ ...current, sending: true, error: '' }))
    try {
      const response = await sendSceneMessage(id, activeSceneNum, content, {
        scope: activeScope === 'auto' ? null : activeScope,
        target_id: activeScope === 'character' ? targetId : null,
      })
      setSessionData(response.data)
      setMessages(response.data.messages || [])
      patchScene(activeSceneNum, {
        stage: response.data.stage,
        status: response.data.status,
      })
      setMessage('')
    } catch {
      setState((current) => ({ ...current, error: 'Unable to save your story note.' }))
    } finally {
      setState((current) => ({ ...current, sending: false }))
    }
  }

  const finalize = async () => {
    try {
      const response = await finalizeScene(id, activeSceneNum)
      setSessionData(response.data)
      setMessages(response.data.messages || [])
      patchScene(activeSceneNum, {
        stage: response.data.stage,
        status: response.data.status,
      })
    } catch {
      setState((current) => ({ ...current, error: 'Unable to finalize this scene.' }))
    }
  }

  if (state.loading) {
    return (
      <AppShell>
        <LoadingState />
      </AppShell>
    )
  }
  if (state.error && !sessionData) {
    return (
      <AppShell>
        <ErrorState message={state.error} />
      </AppShell>
    )
  }

  return (
    <AppShell>
      <section className="mx-auto max-w-6xl py-10">
        <Link to={`/projects/${id}`} className="text-sm text-slate-500 hover:text-violet-300">
          ← Back to {project?.title}
        </Link>
        <div className="mt-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.22em] text-violet-300">Story room</p>
            <h1 className="mt-2 text-3xl font-bold text-white">{project?.title}</h1>
            <p className="mt-2 text-sm text-slate-400">
              Each scene is its own chat with its own extracted state and stage.
            </p>
          </div>
        </div>

        <div className="mt-7 grid gap-5 lg:grid-cols-[240px_1fr]">
          <aside className="studio-card h-fit p-4">
            <div className="mb-3 flex items-center justify-between gap-2">
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-violet-300">Scenes</p>
              <button
                onClick={addScene}
                disabled={state.creating}
                className="secondary-button px-2.5 py-1.5 text-xs"
              >
                {state.creating ? 'Adding...' : '+ New Scene'}
              </button>
            </div>
            <ul className="space-y-1.5">
              {scenes.map((scene) => {
                const isActive = scene.scene_number === activeSceneNum
                return (
                  <li key={scene.id || scene.scene_number}>
                    <button
                      onClick={() => loadScene(scene.scene_number)}
                      disabled={state.sceneLoading && isActive}
                      className={`w-full rounded-xl border px-3 py-2.5 text-left transition ${
                        isActive
                          ? 'border-violet-300/30 bg-violet-500/15 text-violet-100'
                          : 'border-white/[0.08] bg-white/[0.02] text-slate-300 hover:border-white/[0.16] hover:bg-white/[0.06]'
                      }`}
                    >
                      <span className="block text-sm font-semibold">Scene {scene.scene_number}</span>
                      <span className="mt-1 block text-[10px] font-bold uppercase tracking-wider text-slate-500">
                        {scene.status === 'finalized' ? 'finalized' : stageLabel(scene.stage)}
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          </aside>

          <div className="studio-card flex min-h-[560px] flex-col p-4 md:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] pb-4">
              <div>
                <h2 className="font-bold text-white">
                  Scene #{activeSceneNum}
                  {project?.title ? ` · ${project.title}` : ''}
                </h2>
                <p className="mt-1 text-xs text-slate-500">
                  {isHub
                    ? 'Pick an entity below to refine it, or keep writing the story.'
                    : 'Continue the conversation to shape this scene.'}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="rounded-full border border-violet-300/20 bg-violet-300/10 px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-violet-200">
                  {stageLabel(sessionData?.stage)}
                </span>
                <button
                  onClick={finalize}
                  disabled={isFinalized || !messages.length || state.sending}
                  className="secondary-button px-3 py-1.5 text-xs"
                >
                  {isFinalized ? 'Scene Finalized' : 'Finalize Scene'}
                </button>
              </div>
            </div>

            {isHub && (
              <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-white/[0.08] bg-white/[0.02] p-3">
                <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500">
                  Enhancement hub
                </span>
                {[
                  ['auto', 'Auto'],
                  ['background', 'Background'],
                  ['scene', 'Scene'],
                ].map(([scope, label]) => (
                  <button
                    key={scope}
                    onClick={() => selectScope(scope)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                      activeScope === scope
                        ? 'border-violet-300/40 bg-violet-500/20 text-violet-100'
                        : 'border-white/[0.1] text-slate-400 hover:bg-white/[0.06] hover:text-white'
                    }`}
                  >
                    {label}
                  </button>
                ))}
                {characters.length > 0 && (
                  <span className="mx-1 h-5 w-px bg-white/[0.1]" />
                )}
                {characters.map((character) => (
                  <button
                    key={character.id}
                    onClick={() => selectScope('character', character.id)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                      activeScope === 'character' && targetId === character.id
                        ? 'border-amber-300/40 bg-amber-300/15 text-amber-100'
                        : 'border-white/[0.1] text-slate-400 hover:bg-white/[0.06] hover:text-white'
                    }`}
                  >
                    {character.name}
                  </button>
                ))}
              </div>
            )}

            <div className="mt-4 flex-1 space-y-4 overflow-y-auto pr-1">
              {state.sceneLoading ? (
                <LoadingState />
              ) : messages.length ? (
                messages.map((item) => (
                  <div key={item.id} className={`flex ${item.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                    <div
                      className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-6 ${
                        item.role === 'user'
                          ? 'rounded-br-sm bg-violet-500 text-white'
                          : 'rounded-bl-sm border border-white/[0.1] bg-white/[0.05] text-slate-300'
                      }`}
                    >
                      <p className="mb-1 text-[10px] font-bold uppercase tracking-wider opacity-60">
                        {item.role === 'user' ? 'You' : 'AI'}
                      </p>
                      {item.content}
                    </div>
                  </div>
                ))
              ) : (
                <div className="grid h-full min-h-64 place-items-center text-center text-sm text-slate-500">
                  <div>
                    <div className="mx-auto mb-3 text-3xl text-violet-300/50">✦</div>
                    <p>Start shaping this scene with a note, idea, or direction.</p>
                  </div>
                </div>
              )}
            </div>

            {editingLabel && (
              <p className="mt-4 text-xs text-slate-400">
                Editing: <strong className="text-violet-200">{editingLabel}</strong>
              </p>
            )}

            <form onSubmit={send} className="mt-3 flex gap-3 border-t border-white/[0.08] pt-4">
              <input
                value={message}
                onChange={(event) => setMessage(event.target.value)}
                disabled={isFinalized || state.sending}
                placeholder={
                  isFinalized
                    ? 'Scene finalized'
                    : editingLabel
                      ? `Describe changes to ${editingLabel}...`
                      : 'Write a story direction...'
                }
                className="studio-input"
              />
              <button
                disabled={!message.trim() || state.sending || isFinalized}
                className="primary-button"
              >
                {state.sending ? 'Saving...' : 'Send'}
              </button>
            </form>
            {state.error && <p className="mt-3 text-sm text-rose-300">{state.error}</p>}
          </div>
        </div>
      </section>
    </AppShell>
  )
}
