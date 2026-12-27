import React, { useState, useEffect, useRef } from 'react';
import { Conversation, Message, Citation, Document } from '@/lib/types';
import { MessageList } from './message-list';
import { MessageComposer } from './message-composer';
import { SourcePanel } from '../sources/source-panel';
import { api } from '@/lib/api-client';

interface Props {
  conversationId: string;
  activeDocuments: Document[];
  selectedDocIds: string[];
}

export const ChatPanel: React.FC<Props> = ({
  conversationId,
  activeDocuments,
  selectedDocIds,
}) => {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [streamingText, setStreamingText] = useState('');
  const [streamingStage, setStreamingStage] = useState<string | null>(null);
  const [streamingCitations, setStreamingCitations] = useState<Citation[]>([]);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  const loadConversation = async () => {
    try {
      const conv = await api.getConversation(conversationId);
      setMessages(conv.messages || []);
    } catch (err) {
      console.error('Failed to load conversation history:', err);
    }
  };

  useEffect(() => {
    loadConversation();
  }, [conversationId]);

  const handleSendMessage = async (question: string) => {
    setIsLoading(true);
    setStreamingText('');
    setStreamingStage('verifying_documents');
    setStreamingCitations([]);

    // Add optimistic user message to list
    const userMsg: Message = {
      id: `temp_${Date.now()}`,
      role: 'user',
      content: question,
      status: 'completed',
      input_tokens: 0,
      output_tokens: 0,
      latency_ms: 0,
      created_at: new Date().toISOString(),
      citations: [],
    };
    setMessages((prev) => [...prev, userMsg]);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let accumulatedText = '';

    await api.streamQuestion(
      conversationId,
      question,
      selectedDocIds.length > 0 ? selectedDocIds : undefined,
      {
        onToken: (token) => {
          accumulatedText += token;
          setStreamingText(accumulatedText);
        },
        onCitations: (citations) => {
          setStreamingCitations(citations);
        },
        onStatus: (stage) => {
          setStreamingStage(stage);
        },
        onDone: (messageId) => {
          setIsLoading(false);
          setStreamingStage(null);
          setStreamingText('');
          // Refresh conversation from DB
          loadConversation();
        },
        onError: (err) => {
          setIsLoading(false);
          setStreamingStage(null);
          alert(`Error: ${err.message}`);
          loadConversation();
        },
      },
      controller.signal,
    );
  };

  const handleAbort = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsLoading(false);
    setStreamingStage(null);
  };

  return (
    <div className="flex-1 flex overflow-hidden relative">
      <div className="flex-1 flex flex-col bg-slate-50/50">
        <MessageList
          messages={messages}
          streamingText={streamingText}
          streamingStage={streamingStage}
          streamingCitations={streamingCitations}
          isStreaming={isLoading}
          onSelectCitation={(c) => setActiveCitation(c)}
        />

        {messages.length === 0 && !isLoading && activeDocuments.some((d) => d.status === 'ready') && (
          <div className="px-4 py-2 bg-slate-50 border-t border-slate-100">
            <p className="text-[11px] font-medium text-slate-500 mb-1.5">Try a sample query:</p>
            <div className="flex flex-wrap gap-1.5">
              {[
                'What is the range of randomized election timeouts in Raft?',
                'Compare Size-Tiered vs Leveled compaction in LSM-Trees',
                'How does HNSW differ from IVFFlat in pgvector?',
                'What was the stock price of Apple in 2040?',
              ].map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => handleSendMessage(q)}
                  className="text-[11px] px-2.5 py-1 rounded-full bg-white hover:bg-blue-50 text-slate-700 hover:text-blue-700 border border-slate-200 hover:border-blue-300 transition-colors"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        <MessageComposer
          onSendMessage={handleSendMessage}
          onAbort={handleAbort}
          isLoading={isLoading}
          activeDocuments={activeDocuments.filter((d) => selectedDocIds.includes(d.id))}
        />
      </div>

      {activeCitation && (
        <SourcePanel
          citation={activeCitation}
          onClose={() => setActiveCitation(null)}
        />
      )}
    </div>
  );
};
