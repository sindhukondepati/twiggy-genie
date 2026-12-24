import { create } from "zustand";
import { streamAgentChat } from "../services/api";
import type { AgentToolCallTrace } from "../types/api";
import { useCartStore } from "./useCartStore";
import { registerSessionReset } from "./sessionReset";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolCalls: AgentToolCallTrace[];
  guardrailEvents: string[];
  isError?: boolean;
  timestamp: string;
}

interface ChatState {
  conversationId: string | null;
  messages: ChatMessage[];
  isSending: boolean;
  error: string | null;
  requiresConfirmation: boolean;
  confirmationId: string | null;
  requiresHighValueConfirmation: boolean;
  sendMessage: (text: string) => Promise<void>;
  clearPendingConfirmation: () => void;
  resetConversation: () => void;
  clearError: () => void;
}

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export const useChatStore = create<ChatState>((set, get) => ({
  conversationId: null,
  messages: [],
  isSending: false,
  error: null,
  requiresConfirmation: false,
  confirmationId: null,
  requiresHighValueConfirmation: false,

  sendMessage: async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || get().isSending) return;

    const userMessage: ChatMessage = {
      id: makeId("user"),
      role: "user",
      content: trimmed,
      toolCalls: [],
      guardrailEvents: [],
      timestamp: new Date().toISOString(),
    };
    const assistantId = makeId("assistant");
    const placeholder: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolCalls: [],
      guardrailEvents: [],
      timestamp: new Date().toISOString(),
    };

    set((state) => ({
      messages: [...state.messages, userMessage, placeholder],
      isSending: true,
      error: null,
    }));

    const updateAssistant = (updater: (msg: ChatMessage) => ChatMessage) => {
      set((state) => ({
        messages: state.messages.map((m) => (m.id === assistantId ? updater(m) : m)),
      }));
    };

    let shouldRefreshCart = false;
    try {
      await streamAgentChat(trimmed, get().conversationId, {
        onMeta: (meta) => {
          set({
            conversationId: meta.conversation_id,
            requiresConfirmation: meta.requires_confirmation,
            confirmationId: meta.confirmation_id,
            requiresHighValueConfirmation: meta.requires_high_value_confirmation,
          });
          if (meta.guardrail_events?.length) {
            updateAssistant((m) => ({
              ...m,
              guardrailEvents: meta.guardrail_events,
            }));
          }
        },
        onToolCall: (trace) => {
          if (trace.tool_name === "add_to_cart" || trace.tool_name === "place_order") {
            shouldRefreshCart = true;
          }
          updateAssistant((m) => ({
            ...m,
            toolCalls: [...m.toolCalls, trace],
          }));
        },
        onToken: (chunk) => {
          updateAssistant((m) => ({
            ...m,
            content: m.content + chunk,
          }));
        },
        onDone: (finalRes) => {
          set({
            conversationId: finalRes.conversation_id,
            requiresConfirmation: finalRes.requires_confirmation,
            confirmationId: finalRes.confirmation_id,
            requiresHighValueConfirmation: finalRes.requires_high_value_confirmation,
          });
          updateAssistant((m) => ({
            ...m,
            content: finalRes.reply,
            toolCalls: finalRes.tool_calls,
            guardrailEvents: finalRes.guardrail_events,
          }));
        },
        onError: (errMsg) => {
          set({ error: errMsg });
          updateAssistant((m) => ({
            ...m,
            content: errMsg,
            isError: true,
          }));
        },
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to send message.";
      set({ error: msg });
      updateAssistant((m) => ({
        ...m,
        content: msg,
        isError: true,
      }));
    } finally {
      set({ isSending: false });
      if (shouldRefreshCart) {
        void useCartStore.getState().refreshCart();
      }
    }
  },

  clearPendingConfirmation: () =>
    set({
      requiresConfirmation: false,
      confirmationId: null,
      requiresHighValueConfirmation: false,
    }),

  resetConversation: () =>
    set({
      conversationId: null,
      messages: [],
      isSending: false,
      error: null,
      requiresConfirmation: false,
      confirmationId: null,
      requiresHighValueConfirmation: false,
    }),

  clearError: () => set({ error: null }),
}));

registerSessionReset(() => {
  useChatStore.getState().resetConversation();
});
