interface ChatMessageProps {
  role: 'user' | 'assistant';
  content: string;
  isStreaming?: boolean;
}

export function ChatMessage({ role, content, isStreaming }: ChatMessageProps) {
  const isUser = role === 'user';
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'} mb-4`}>
      {!isUser && (
        <div className="w-8 h-8 rounded-lg bg-emerald-500/20 flex items-center justify-center mr-3 shrink-0">
          <span className="text-emerald-400 text-sm font-bold">I</span>
        </div>
      )}
      <div className={`max-w-[75%] rounded-2xl px-4 py-3 ${
        isUser 
          ? 'bg-emerald-500/10 text-slate-100 rounded-br-md' 
          : 'bg-slate-800/50 text-slate-200 border border-slate-700/50 rounded-bl-md'
      }`}>
        <p className="text-sm leading-relaxed whitespace-pre-wrap">
          {content}
          {isStreaming && <span className="inline-block w-2 h-4 bg-emerald-400 ml-0.5 animate-pulse" />}
        </p>
      </div>
      {isUser && (
        <div className="w-8 h-8 rounded-lg bg-slate-700/50 flex items-center justify-center ml-3 shrink-0">
          <span className="text-slate-400 text-sm font-bold">U</span>
        </div>
      )}
    </div>
  );
}
