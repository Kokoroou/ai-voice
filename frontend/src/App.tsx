import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2, Mic, MicOff, Radio, Wifi, WifiOff } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';

const AVATAR_IMAGE_URL =
  'https://media.easy-peasy.ai/f3bd0ad0-6e14-44cf-a335-82cbec4f9590/7f7d623d-be9c-4cab-8c7b-ba1e552350a1.png';

const WS_URL =
  (import.meta.env.VITE_WS_URL as string | undefined) || 'ws://localhost:8000/ws';

type AppState = 'idle' | 'connecting' | 'recording' | 'processing' | 'speaking';

export default function App() {
  const [appState, setAppState] = useState<AppState>('idle');
  const [wsConnected, setWsConnected] = useState(false);
  const [transcript, setTranscript] = useState('');
  const [userVolume, setUserVolume] = useState(0);

  // Keep a ref in sync so WS callbacks always see current state
  const appStateRef = useRef<AppState>('idle');
  useEffect(() => {
    appStateRef.current = appState;
  }, [appState]);

  const wsRef = useRef<WebSocket | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const nextPlayTimeRef = useRef(0);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const animFrameRef = useRef(0);

  // ── Audio playback ────────────────────────────────────────────────────────

  const playWavChunk = useCallback(async (data: ArrayBuffer) => {
    const ctx = audioCtxRef.current;
    if (!ctx) return;
    try {
      const audioBuffer = await ctx.decodeAudioData(data.slice(0));
      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;
      source.connect(ctx.destination);
      const startTime = Math.max(nextPlayTimeRef.current, ctx.currentTime);
      source.start(startTime);
      nextPlayTimeRef.current = startTime + audioBuffer.duration;
    } catch (e) {
      console.warn('Audio decode error', e);
    }
  }, []);

  // ── Recording ─────────────────────────────────────────────────────────────

  const stopRecording = useCallback(() => {
    cancelAnimationFrame(animFrameRef.current);
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.stop();
    }
    recorderRef.current = null;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    analyserRef.current = null;
    setUserVolume(0);
  }, []);

  const startRecording = useCallback(
    async (ws: WebSocket) => {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          sampleRate: 16000,
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      streamRef.current = stream;

      // Volume visualiser
      const tmpCtx = new AudioContext({ sampleRate: 16000 });
      const src = tmpCtx.createMediaStreamSource(stream);
      const analyser = tmpCtx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      analyserRef.current = analyser;
      const buf = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteFrequencyData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += buf[i];
        setUserVolume((sum / buf.length) / 255);
        animFrameRef.current = requestAnimationFrame(tick);
      };
      tick();

      // MediaRecorder — prefer opus inside webm
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : 'audio/webm';
      const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 16000 });
      recorderRef.current = recorder;

      recorder.ondataavailable = (e) => {
        if (
          e.data.size > 0 &&
          ws.readyState === WebSocket.OPEN &&
          appStateRef.current === 'recording'
        ) {
          e.data.arrayBuffer().then((buf) => ws.send(buf));
        }
      };

      recorder.start(250); // 250 ms chunks
      ws.send(JSON.stringify({ type: 'start_recording' }));
      setAppState('recording');
    },
    [],
  );

  // ── Session lifecycle ─────────────────────────────────────────────────────

  const disconnect = useCallback(() => {
    stopRecording();
    wsRef.current?.close();
    wsRef.current = null;
    audioCtxRef.current?.close();
    audioCtxRef.current = null;
    nextPlayTimeRef.current = 0;
    setWsConnected(false);
    setAppState('idle');
    setTranscript('');
  }, [stopRecording]);

  const connect = useCallback(async () => {
    setAppState('connecting');

    try {
      const ws = new WebSocket(WS_URL);
      ws.binaryType = 'arraybuffer';
      wsRef.current = ws;

      // Playback audio context (22 050 Hz to match Piper TTS output)
      audioCtxRef.current = new AudioContext({ latencyHint: 'interactive', sampleRate: 22050 });
      nextPlayTimeRef.current = audioCtxRef.current.currentTime;

      ws.onopen = () => setWsConnected(true);

      ws.onmessage = async (event) => {
        // Binary → WAV chunk from TTS
        if (event.data instanceof ArrayBuffer) {
          await playWavChunk(event.data);
          return;
        }

        const msg = JSON.parse(event.data as string) as {
          type: string;
          text?: string;
          message?: string;
        };

        switch (msg.type) {
          case 'session_ready':
            await startRecording(ws);
            break;

          case 'processing':
            stopRecording();
            setAppState('processing');
            break;

          case 'transcript':
            if (msg.text) setTranscript(msg.text);
            break;

          case 'audio_ready':
            setAppState('speaking');
            break;

          case 'idle':
            // Server sent idle after empty transcript — resume recording
            if (ws.readyState === WebSocket.OPEN) {
              setTranscript('');
              await startRecording(ws);
            }
            break;

          case 'done': {
            // Wait for scheduled audio to finish, then resume recording
            const ctx = audioCtxRef.current;
            const delay = ctx
              ? Math.max(0, nextPlayTimeRef.current - ctx.currentTime) * 1000 + 200
              : 200;
            setTimeout(async () => {
              if (wsRef.current?.readyState === WebSocket.OPEN) {
                setTranscript('');
                await startRecording(wsRef.current);
              }
            }, delay);
            break;
          }

          case 'error':
            console.error('Server error:', msg.message);
            disconnect();
            break;
        }
      };

      ws.onclose = () => disconnect();
      ws.onerror = (err) => {
        console.error('WebSocket error', err);
        disconnect();
      };
    } catch (err) {
      console.error('Connect failed:', err);
      disconnect();
    }
  }, [startRecording, stopRecording, disconnect, playWavChunk]);

  // ── Toggle ────────────────────────────────────────────────────────────────

  const toggleSession = useCallback(() => {
    if (appState === 'idle') {
      connect();
    } else {
      disconnect();
    }
  }, [appState, connect, disconnect]);

  // Cleanup on unmount
  useEffect(() => () => { disconnect(); }, [disconnect]);

  const isActive = appState !== 'idle' && appState !== 'connecting';
  const buttonDisabled = appState === 'processing' || appState === 'speaking';

  return (
    <div className="fixed inset-0 bg-[#f8f9fa] text-slate-800 flex flex-col font-sans overflow-hidden">

      {/* Status bar — top right */}
      <div className="absolute top-0 right-0 p-4 flex items-center gap-3 z-50">
        {appState === 'recording' && (
          <motion.div
            className="text-red-400"
            animate={{ opacity: [1, 0.3, 1] }}
            transition={{ repeat: Infinity, duration: 1.5 }}
          >
            <Radio size={15} />
          </motion.div>
        )}
        <motion.div
          className="text-slate-400/80"
          animate={{ color: wsConnected ? '#22c55e' : '#94a3b8' }}
        >
          {wsConnected ? <Wifi size={15} /> : <WifiOff size={15} />}
        </motion.div>
      </div>

      {/* Avatar — fills upper portion */}
      <div className="absolute inset-0">
        <div className="relative w-full h-[65vh] md:h-[75vh] overflow-hidden">

          {/* State glow overlay */}
          <motion.div
            className="absolute inset-0 pointer-events-none"
            animate={{
              background:
                appState === 'recording'
                  ? 'radial-gradient(ellipse at 50% 40%, rgba(59,130,246,0.18) 0%, transparent 65%)'
                  : appState === 'speaking'
                  ? 'radial-gradient(ellipse at 50% 40%, rgba(139,92,246,0.18) 0%, transparent 65%)'
                  : appState === 'processing'
                  ? 'radial-gradient(ellipse at 50% 40%, rgba(234,179,8,0.12) 0%, transparent 65%)'
                  : 'radial-gradient(ellipse at 50% 40%, rgba(0,0,0,0) 0%, transparent 65%)',
            }}
            transition={{ duration: 0.7 }}
          />

          {/* Avatar image with breathing/pulse animation */}
          <motion.img
            src={AVATAR_IMAGE_URL}
            alt="AI Companion"
            className="w-full h-full object-cover object-top"
            referrerPolicy="no-referrer"
            animate={
              appState === 'idle'
                ? { scale: [1, 1.006, 1] }
                : appState === 'processing'
                ? { scale: [1, 1.01, 1] }
                : appState === 'recording'
                ? { scale: 1 + userVolume * 0.02 }
                : { scale: 1 }
            }
            transition={
              appState === 'idle'
                ? { repeat: Infinity, duration: 4, ease: 'easeInOut' }
                : appState === 'processing'
                ? { repeat: Infinity, duration: 1.4, ease: 'easeInOut' }
                : { type: 'spring', stiffness: 300, damping: 20 }
            }
          />

          {/* Gradient fade into bottom section */}
          <div className="absolute bottom-0 left-0 right-0 h-48 bg-gradient-to-t from-[#f8f9fa] to-transparent" />
        </div>
      </div>

      {/* Bottom interaction area */}
      <div className="absolute bottom-0 left-0 right-0 h-[35vh] md:h-[25vh] flex flex-col items-center justify-end pb-10 px-6 z-20">

        {/* Subtitle zone */}
        <div className="w-full max-w-lg mb-8 min-h-[72px] flex flex-col justify-end items-center text-center">
          <AnimatePresence mode="wait">
            {appState === 'processing' && (
              <motion.p
                key="ellipsis"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: [0.4, 1, 0.4] }}
                exit={{ opacity: 0 }}
                transition={{ repeat: Infinity, duration: 1.2 }}
                className="text-slate-400 text-lg tracking-widest"
              >
                ...
              </motion.p>
            )}
            {appState === 'recording' && !transcript && (
              <motion.p
                key="listening"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="text-slate-400 text-base"
              >
                Đang nghe...
              </motion.p>
            )}
            {(appState === 'recording' || appState === 'speaking') && transcript && (
              <motion.p
                key={transcript}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="text-slate-400 text-sm md:text-base"
              >
                {transcript}
              </motion.p>
            )}
          </AnimatePresence>
        </div>

        {/* Waveforms + Mic button row */}
        <div className="relative flex items-center justify-center w-full max-w-xs">

          {/* User waveform — left side */}
          <div className="flex-1 flex justify-end items-center gap-1 pr-6 h-12">
            {appState === 'recording' &&
              [...Array(5)].map((_, i) => (
                <motion.div
                  key={`u-${i}`}
                  className="w-1 bg-slate-300 rounded-full"
                  animate={{ height: Math.max(4, userVolume * 52) }}
                  transition={{ type: 'spring', stiffness: 300, damping: 20 }}
                />
              ))}
          </div>

          {/* Mic button */}
          <button
            onClick={toggleSession}
            disabled={buttonDisabled}
            className="relative z-10 flex-shrink-0 outline-none disabled:cursor-not-allowed"
          >
            <motion.div
              className={[
                'w-20 h-20 rounded-full flex items-center justify-center shadow-xl border border-white/50 backdrop-blur-md transition-colors',
                appState === 'idle'
                  ? 'bg-white text-slate-400 hover:bg-slate-50'
                  : appState === 'connecting'
                  ? 'bg-blue-50 text-blue-400'
                  : appState === 'recording'
                  ? 'bg-gradient-to-tr from-cyan-400 via-blue-500 to-blue-600 text-white'
                  : appState === 'processing'
                  ? 'bg-amber-50 text-amber-400'
                  : 'bg-gradient-to-tr from-violet-400 via-purple-500 to-blue-500 text-white',
              ].join(' ')}
              animate={{
                scale:
                  appState === 'recording' ? 1 + userVolume * 0.12 : 1,
                opacity: buttonDisabled ? 0.6 : 1,
              }}
              transition={{ type: 'spring', stiffness: 400, damping: 25 }}
            >
              {appState === 'connecting' || appState === 'processing' ? (
                <Loader2 size={32} className="animate-spin" />
              ) : appState === 'idle' ? (
                <MicOff size={32} />
              ) : (
                <Mic size={32} className={appState === 'recording' ? 'animate-pulse' : ''} />
              )}
            </motion.div>

            {/* Glow ring */}
            {isActive && (
              <motion.div
                className="absolute inset-0 rounded-full -z-10 blur-xl"
                style={{
                  background:
                    appState === 'speaking'
                      ? 'rgba(139,92,246,0.3)'
                      : 'rgba(59,130,246,0.3)',
                }}
                animate={{ scale: 1 + userVolume * 2.2 }}
                transition={{ type: 'spring', stiffness: 300, damping: 20 }}
              />
            )}
          </button>

          {/* AI waveform — right side, animated during speaking */}
          <div className="flex-1 flex justify-start items-center gap-1 pl-6 h-12">
            {appState === 'speaking' &&
              [...Array(5)].map((_, i) => (
                <motion.div
                  key={`a-${i}`}
                  className="w-1 bg-violet-400 rounded-full"
                  animate={{ height: [6, 28, 10, 36, 8][i % 5] }}
                  transition={{
                    repeat: Infinity,
                    repeatType: 'reverse',
                    duration: 0.5 + i * 0.12,
                    ease: 'easeInOut',
                  }}
                />
              ))}
          </div>

        </div>
      </div>
    </div>
  );
}
