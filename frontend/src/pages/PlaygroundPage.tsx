import { useState, useEffect, useRef, useCallback } from 'react';
import { fetchModels, streamChat, ChatMessage as ChatMessageType, Model } from '../lib/openai';
import { ChatMessage } from '../components/ChatMessage';
import { ChatInput } from '../components/ChatInput';
import { Skeleton } from '../components/Skeleton';

interface ConversationMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  isStreaming?: boolean;
}

export default function PlaygroundPage() {
  const [models, setModels] = useState<Model[]>([]);
  const [selectedModel, setSelectedModel] = useState<string>('');
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [temperature, setTemperature] = useState(0.7);
  const [maxTokens, setMaxTokens] = useState(2048);
  const [showModelDropdown, setShowModelDropdown] = useState(false);
  const [loadingModels, setLoadingModels] = useState(true);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  // Fetch models on mount
  useEffect(() => {
    const loadModels = async () => {
      try {
        const data = await fetchModels();
        setModels(data);
        if (data.length > 0 && !selectedModel) {
          setSelectedModel(data[0].id);
        }
      } catch {
        setError('Failed to load models. Ensure the server is running.');
      } finally {
        setLoadingModels(false);
      }
    };
    loadModels();
  }, []);

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // Cleanup abort controller on unmount
  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const handleSend = useCallback(async (content: string) => {
    if (!selectedModel || isLoading) return;

    setError(null);
    const userMessage: ConversationMessage = {
      id: `msg-${Date.now()}-user`,
      role: 'user',
      content,
    };

    const assistantMessage: ConversationMessage = {
      id: `msg-${Date.now()}-assistant`,
      role: 'assistant',
      content: '',
      isStreaming: true,
    };

    setMessages(prev => [...prev, userMessage, assistantMessage]);
    setIsLoading(true);

    const apiMessages: ChatMessageType[] = [
      ...messages.map(m => ({ role: m.role, content: m.content } as ChatMessageType)),
      { role: 'user', content },
    ];

    try {
      abortControllerRef.current = new AbortController();
      let fullContent = '';

      for await (const chunk of streamChat({
        model: selectedModel,
        messages: apiMessages,
        temperature,
        max_tokens: maxTokens,
      })) {
        fullContent += chunk;
        setMessages(prev =>
          prev.map(m =>
            m.id === assistantMessage.id ? { ...m, content: fullContent } : m
          )
        );
      }

      setMessages(prev =>
        prev.map(m =>
          m.id === assistantMessage.id ? { ...m, isStreaming: false } : m
        )
      );
    } catch (err) {
      const errorMessage = err instanceof Error ? err.message : 'Unknown error occurred';
      setError(errorMessage);
      setMessages(prev =>
        prev.map(m =>
          m.id === assistantMessage.id
            ? { ...m, content: m.content || '[Error: No response]', isStreaming: false }
            : m
        )
      );
    } finally {
      setIsLoading(false);
      abortControllerRef.current = null;
    }
  }, [selectedModel, isLoading, messages, temperature, maxTokens]);

  const handleClearChat = useCallback(() => {
    setMessages([]);
    setError(null);
  }, []);

  const selectedModelLabel = models.find(m => m.id === selectedModel)?.id || selectedModel;

  return (
    <div className="flex flex-col h-[calc(100vh-3.5rem)] -mx-4 md:-mx-6">
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 md:px-6 py-3 border-b border-slate-700/50 bg-slate-900/50 backdrop-blur">
        <div className="flex items-center gap-3">
          {/* Model selector */}
          <div className="relative">
            <button
              onClick={() => setShowModelDropdown(!showModelDropdown)}
              disabled={loadingModels}
              className="flex items-center gap-2 px-3 py-1.5 bg-slate-800/50 border border-slate-700/50 rounded-lg text-sm text-slate-200 hover:border-slate-600/50 transition-colors disabled:opacity-50"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-emerald-400">
                <path d="M12 2L2 7l10 5 10-5-10-5z" />
                <path d="M2 17l10 5 10-5" />
                <path d="M2 12l10 5 10-5" />
              </svg>
              {loadingModels ? 'Loading...' : selectedModelLabel || 'Select model'}
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M6 9l6 6 6-6" />
              </svg>
            </button>

            {showModelDropdown && (
              <div className="absolute top-full left-0 mt-1 w-64 bg-slate-800 border border-slate-700/50 rounded-lg shadow-xl z-10 overflow-hidden">
                {models.length === 0 ? (
                  <div className="px-4 py-3 text-sm text-slate-500">No models available</div>
                ) : (
                  models.map(model => (
                    <button
                      key={model.id}
                      onClick={() => {
                        setSelectedModel(model.id);
                        setShowModelDropdown(false);
                      }}
                      className={`w-full text-left px-4 py-2.5 text-sm hover:bg-slate-700/50 transition-colors ${
                        model.id === selectedModel ? 'text-emerald-400 bg-emerald-500/10' : 'text-slate-200'
                      }`}
                    >
                      <div className="font-medium">{model.id}</div>
                      <div className="text-xs text-slate-500">{model.owned_by}</div>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
        </div>

        <button
          onClick={handleClearChat}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 rounded-lg transition-colors"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <path d="M3 6h18M8 6V4a2 2 0 012-2h4a2 2 0 012 2v2m3 0v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6h14z" />
          </svg>
          Clear chat
        </button>
      </div>

      {/* Main content area */}
      <div className="flex flex-1 overflow-hidden">
        {/* Chat area */}
        <div className="flex-1 flex flex-col min-w-0">
          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-4 md:px-6 py-4">
            {loadingModels ? (
              <div className="space-y-6 max-w-3xl mx-auto">
                <div className="flex gap-3">
                  <div className="w-8 h-8 rounded-full bg-slate-700/50 animate-pulse flex-shrink-0" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-24" />
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-3/4" />
                  </div>
                </div>
                <div className="flex gap-3 flex-row-reverse">
                  <div className="w-8 h-8 rounded-full bg-emerald-500/20 animate-pulse flex-shrink-0" />
                  <div className="flex-1 space-y-2">
                    <Skeleton className="h-4 w-20 ml-auto" />
                    <Skeleton className="h-4 w-full ml-auto" />
                    <Skeleton className="h-4 w-2/3 ml-auto" />
                  </div>
                </div>
              </div>
            ) : messages.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center">
                <div className="w-16 h-16 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center mb-4">
                  <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" className="text-emerald-400">
                    <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
                  </svg>
                </div>
                <h3 className="text-lg font-semibold text-slate-200 mb-2">Chat Playground</h3>
                <p className="text-sm text-slate-500 max-w-sm">
                  Select a model and start chatting. Test streaming responses and tune parameters in real-time.
                </p>
              </div>
            ) : (
              <>
                {messages.map(msg => (
                  <ChatMessage
                    key={msg.id}
                    role={msg.role}
                    content={msg.content}
                    isStreaming={msg.isStreaming}
                  />
                ))}
                <div ref={messagesEndRef} />
              </>
            )}
          </div>

          {/* Error display */}
          {error && (
            <div className="mx-4 md:mx-6 mb-3 px-4 py-3 bg-rose-500/10 border border-rose-500/20 rounded-lg">
              <div className="flex items-start gap-2">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-rose-400 mt-0.5 shrink-0">
                  <circle cx="12" cy="12" r="10" />
                  <line x1="12" y1="8" x2="12" y2="12" />
                  <line x1="12" y1="16" x2="12.01" y2="16" />
                </svg>
                <p className="text-sm text-rose-300">{error}</p>
              </div>
            </div>
          )}

          {/* Input */}
          <div className="px-4 md:px-6 pb-3">
            <ChatInput onSend={handleSend} disabled={isLoading || !selectedModel} />
          </div>
        </div>

        {/* Parameters sidebar */}
        <div className="w-64 border-l border-slate-700/50 bg-slate-900/30 p-4 space-y-6 overflow-y-auto hidden lg:block">
          <div>
            <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">Parameters</h4>
          </div>

          {/* Temperature */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label htmlFor="temperature" className="text-sm text-slate-300">Temperature</label>
              <span className="text-xs font-mono text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded">
                {temperature.toFixed(1)}
              </span>
            </div>
            <input
              id="temperature"
              type="range"
              min="0"
              max="2"
              step="0.1"
              value={temperature}
              onChange={(e) => setTemperature(parseFloat(e.target.value))}
              className="w-full h-1.5 bg-slate-700 rounded-full appearance-none cursor-pointer accent-emerald-500"
            />
            <div className="flex justify-between text-xs text-slate-500">
              <span>0</span>
              <span>2</span>
            </div>
          </div>

          {/* Max tokens */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label htmlFor="max-tokens" className="text-sm text-slate-300">Max Tokens</label>
              <span className="text-xs font-mono text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded">
                {maxTokens}
              </span>
            </div>
            <input
              id="max-tokens"
              type="range"
              min="1"
              max="4096"
              step="1"
              value={maxTokens}
              onChange={(e) => setMaxTokens(parseInt(e.target.value, 10))}
              className="w-full h-1.5 bg-slate-700 rounded-full appearance-none cursor-pointer accent-emerald-500"
            />
            <div className="flex justify-between text-xs text-slate-500">
              <span>1</span>
              <span>4096</span>
            </div>
          </div>

          {/* Info */}
          <div className="pt-4 border-t border-slate-700/50">
            <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">About</h4>
            <p className="text-xs text-slate-500 leading-relaxed">
              Messages are sent to the OpenAI-compatible API endpoint. Streaming responses update in real-time.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
