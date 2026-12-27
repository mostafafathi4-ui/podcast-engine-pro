import { createDictationSession } from './api'

export interface DictationCapture {
  stop: () => void
  cancel: () => void
}

export async function captureDictation(
  onText: (text: string) => void,
  onState: (state: string) => void,
  onError: (message: string) => void,
  signal: AbortSignal,
): Promise<DictationCapture> {
  let media: MediaStream | undefined
  let context: AudioContext | undefined
  let socket: WebSocket | undefined
  let node: AudioWorkletNode | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let finished = false
  let stopping = false
  const cancel = () => {
    if (finished) return
    finished = true
    clearTimeout(timer)
    media?.getTracks().forEach(track => track.stop())
    node?.disconnect()
    if (context && context.state !== 'closed') void context.close()
    socket?.close()
    signal.removeEventListener('abort', cancel)
    onState('idle')
  }
  const fail = (message: string) => {
    if (finished) return
    cancel()
    onError(message)
  }
  const stop = () => {
    if (finished || stopping || !node) return
    stopping = true
    clearTimeout(timer)
    onState('finishing')
    node.port.postMessage('close')
    timer = setTimeout(() => fail('no final text received; dictation was not retried'), 30000)
  }
  signal.addEventListener('abort', cancel, { once: true })
  try {
    if (signal.aborted) throw new Error('dictation cancelled')
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
      throw new Error('microphone dictation needs a supported browser on localhost or HTTPS')
    }
    onState('connecting')
    media = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, sampleRate: 16000 } })
    if (signal.aborted) { media.getTracks().forEach(track => track.stop()); return { stop, cancel } }
    context = new AudioContext({ sampleRate: 16000 })
    if (context.sampleRate !== 16000) throw new Error('this browser cannot capture at 16 kHz')
    await context.resume()
    await context.audioWorklet.addModule(`${import.meta.env.BASE_URL}dictation-pcm.js`)
    if (signal.aborted) { if (context.state !== 'closed') void context.close(); return { stop, cancel } }
    const session = await createDictationSession()
    if (signal.aborted) return { stop, cancel }
    socket = new WebSocket(session.url, ['speechify', session.value])
    socket.onmessage = ({ data }: MessageEvent<string>) => {
      if (finished) return
      let event: { type?: string; text?: string }
      try { event = JSON.parse(data) as typeof event } catch { fail('invalid dictation response'); return }
      if (event.type === 'dictation.started' && context && media && !node) {
        node = new AudioWorkletNode(context, 'dictation-pcm')
        node.port.onmessage = ({ data }: MessageEvent<ArrayBuffer | string>) => {
          if (finished || socket?.readyState !== WebSocket.OPEN) return
          if (data === 'closed') {
            socket.send(JSON.stringify({ type: 'input.close' }))
            media?.getTracks().forEach(track => track.stop())
            if (context?.state === 'running') void context.suspend()
          } else if (data instanceof ArrayBuffer) {
            if (socket.bufferedAmount > 256 * 1024) { fail('connection too slow; dictation stopped'); return }
            socket.send(data)
          }
        }
        context.createMediaStreamSource(media).connect(node)
        const silent = context.createGain()
        silent.gain.value = 0
        node.connect(silent).connect(context.destination)
        clearTimeout(timer)
        timer = setTimeout(stop, 120000)
        onState('recording')
      } else if (event.type === 'dictation.done') {
        if (typeof event.text !== 'string') { fail('invalid final dictation text'); return }
        const text = event.text
        cancel()
        onText(text) // Never insert dictation.partial or transcript.
      } else if (event.type === 'dictation.error') {
        fail('dictation failed; no text inserted and no automatic retry')
      }
    }
    socket.onerror = () => fail('dictation connection failed; check Speechify access and balance')
    socket.onclose = () => { if (!finished) fail('connection closed without final text; no automatic retry') }
    timer = setTimeout(() => fail('dictation connection timed out'), 20000)
    return { stop, cancel }
  } catch (error) {
    media?.getTracks().forEach(track => track.stop())
    if (context && context.state !== 'closed') void context.close()
    cancel()
    throw error
  }
}
