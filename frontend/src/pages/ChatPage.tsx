import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Loader2,
  RotateCcw,
  Send,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  User as UserIcon,
  Wrench,
} from "lucide-react";
import { Alert } from "../components/Alert";
import { useAuthStore } from "../store/useAuthStore";
import { useCartStore } from "../store/useCartStore";
import { useChatStore } from "../store/useChatStore";
import { DIET_LABELS, formatINR, getToolActivityLabel } from "../utils/format";

const QUICK_PROMPTS = [
  "Find good vegetarian restaurants in Hyderabad.",
  "Show me my cart.",
  "Preview my order.",
  "Where is my order?",
];

export function ChatPage() {
  const profile = useAuthStore((s) => s.profile);
  const cart = useCartStore((s) => s.cart);
  const {
    messages,
    isSending,
    error,
    requiresConfirmation,
    confirmationId,
    requiresHighValueConfirmation,
    sendMessage,
    resetConversation,
    clearError,
  } = useChatStore();

  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (typeof endRef.current?.scrollIntoView === "function") {
      endRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages.length, isSending]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isSending) return;
    const text = input;
    setInput("");
    await sendMessage(text);
  };

  const handlePromptClick = (prompt: string) => {
    if (isSending) return;
    void sendMessage(prompt);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      {/* Main AI Genie Chat Panel */}
      <section className="flex h-[calc(100vh-8.5rem)] min-h-[540px] flex-col rounded-2xl border border-stone-200 bg-white shadow-sm lg:col-span-2">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-600 text-white">
              <Sparkles className="h-4 w-4" />
            </span>
            <div>
              <h1 className="text-base font-bold text-stone-900">Twiggy Genie</h1>
              <p className="text-xs text-stone-500">
                Conversational ordering protected by code-enforced guardrails
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={resetConversation}
            disabled={isSending || messages.length === 0}
            className="inline-flex items-center gap-1.5 rounded-lg border border-stone-200 px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:bg-stone-100 disabled:opacity-40"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            New chat
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5" aria-live="polite">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center text-center">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-100 text-orange-600">
                <Bot className="h-6 w-6" />
              </span>
              <h2 className="mt-4 text-lg font-bold text-stone-900">What are you craving today?</h2>
              <p className="mt-1 max-w-md text-sm text-stone-500">
                Ask Genie to discover restaurants, check menus against your diet and allergens,
                manage your cart, preview orders, or track deliveries.
              </p>
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => handlePromptClick(prompt)}
                    className="rounded-full border border-stone-200 bg-stone-50 px-3.5 py-2 text-xs font-medium text-stone-700 transition hover:border-orange-300 hover:bg-orange-50 hover:text-orange-800"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.role === "user";
              return (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser && (
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-orange-100 text-orange-700">
                      <Bot className="h-4 w-4" />
                    </span>
                  )}

                  <div className={`max-w-[82%] space-y-2 ${isUser ? "items-end" : "items-start"}`}>
                    {!isUser && msg.toolCalls.length > 0 && (
                      <div className="flex flex-wrap gap-1.5" aria-label="Tool activity">
                        {msg.toolCalls.map((tc, idx) => (
                          <span
                            key={`${tc.tool_name}-${idx}`}
                            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                              tc.status === "ok"
                                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                                : tc.status === "blocked"
                                  ? "border-amber-200 bg-amber-50 text-amber-900"
                                  : "border-red-200 bg-red-50 text-red-700"
                            }`}
                          >
                            {tc.status === "ok" ? (
                              <CheckCircle2 className="h-3 w-3" />
                            ) : tc.status === "blocked" ? (
                              <ShieldCheck className="h-3 w-3" />
                            ) : (
                              <AlertTriangle className="h-3 w-3" />
                            )}
                            {getToolActivityLabel(tc.tool_name)}
                          </span>
                        ))}
                      </div>
                    )}

                    <div
                      className={`whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${
                        isUser
                          ? "bg-stone-900 text-white"
                          : msg.isError
                            ? "border border-red-200 bg-red-50 text-red-800"
                            : "border border-stone-200 bg-stone-50 text-stone-900"
                      }`}
                    >
                      {msg.content ? (
                        msg.content
                      ) : isSending ? (
                        <span className="inline-flex items-center gap-2 text-stone-500">
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-orange-600" />
                          Thinking...
                        </span>
                      ) : (
                        <span className="text-stone-500">No response received.</span>
                      )}
                    </div>

                    {!isUser && msg.guardrailEvents.length > 0 && (
                      <div className="space-y-1">
                        {msg.guardrailEvents.map((evt, idx) => (
                          <p
                            key={idx}
                            className="inline-flex items-center gap-1 text-[11px] font-medium text-stone-500"
                          >
                            <Wrench className="h-3 w-3 text-orange-600" />
                            {evt}
                          </p>
                        ))}
                      </div>
                    )}
                  </div>

                  {isUser && (
                    <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-stone-200 text-stone-700">
                      <UserIcon className="h-4 w-4" />
                    </span>
                  )}
                </div>
              );
            })
          )}
          <div ref={endRef} />
        </div>

        {error && (
          <div className="px-5 pb-2">
            <Alert variant="error" message={error} onDismiss={clearError} />
          </div>
        )}

        {requiresConfirmation && confirmationId && (
          <div className="mx-5 mb-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
            <p className="font-semibold">
              {requiresHighValueConfirmation
                ? "Additional confirmation required (order total exceeds ₹2,000)"
                : "Order preview ready — explicit confirmation required"}
            </p>
            <p className="mt-0.5">
              Reply &ldquo;Yes, place the order&rdquo; to confirm in chat, or review and confirm safely on the checkout page.
            </p>
            <Link
              to="/checkout"
              className="mt-2 inline-block font-semibold text-orange-700 underline hover:text-orange-800"
            >
              Open Order Confirmation →
            </Link>
          </div>
        )}

        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="flex items-center gap-2 border-t border-stone-200 p-4"
        >
          <label htmlFor="chat-input" className="sr-only">
            Message Twiggy Genie
          </label>
          <input
            id="chat-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            disabled={isSending}
            placeholder="Ask Genie to find dishes, update your cart, or track an order..."
            className="flex-1 rounded-xl border border-stone-300 px-4 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20 disabled:bg-stone-100"
          />
          <button
            type="submit"
            disabled={isSending || !input.trim()}
            aria-label="Send message"
            className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm transition hover:bg-orange-700 disabled:opacity-50"
          >
            {isSending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          </button>
        </form>
      </section>

      {/* Side Context Panel: Active Profile Guardrails + Live Cart */}
      <aside className="space-y-4">
        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-stone-900">Active Guardrails</h2>
            <Link to="/profile" className="text-xs font-semibold text-orange-600 hover:text-orange-700">
              Edit
            </Link>
          </div>
          <dl className="mt-3 space-y-2 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-stone-500">Diet</dt>
              <dd className="font-semibold text-stone-900">
                {profile?.diet ? DIET_LABELS[profile.diet] : "No restriction"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stone-500">Allergens blocked</dt>
              <dd className="text-right font-semibold capitalize text-stone-900">
                {profile?.allergens.length
                  ? profile.allergens.map((a) => a.replace("_", " ")).join(", ")
                  : "None"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stone-500">Default budget</dt>
              <dd className="font-semibold text-stone-900">
                {profile?.default_budget ? formatINR(profile.default_budget) : "Not set"}
              </dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-stone-500">City</dt>
              <dd className="font-semibold text-stone-900">{profile?.city ?? "Not set"}</dd>
            </div>
          </dl>
        </div>

        <div className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="inline-flex items-center gap-1.5 text-sm font-bold text-stone-900">
              <ShoppingBag className="h-4 w-4 text-orange-600" />
              Live Cart
            </h2>
            <span className="text-xs font-semibold text-stone-500">
              {cart?.item_count ?? 0} item(s)
            </span>
          </div>

          {!cart || cart.items.length === 0 ? (
            <p className="mt-3 text-xs text-stone-500">
              Your cart is empty. Items added via chat or menu appear here live.
            </p>
          ) : (
            <div className="mt-3 space-y-3">
              <p className="text-xs font-semibold text-stone-700">{cart.restaurant_name}</p>
              <ul className="space-y-1.5 text-xs">
                {cart.items.map((item) => (
                  <li key={item.id} className="flex justify-between gap-2 text-stone-600">
                    <span className="truncate">
                      {item.quantity}× {item.dish_name}
                    </span>
                    <span className="font-medium text-stone-900">{formatINR(item.line_total)}</span>
                  </li>
                ))}
              </ul>
              <div className="flex justify-between border-t border-stone-100 pt-2.5 text-sm font-bold text-stone-900">
                <span>Total</span>
                <span>{formatINR(cart.total_amount)}</span>
              </div>
              <Link
                to="/checkout"
                className="block w-full rounded-xl bg-orange-600 px-3 py-2 text-center text-xs font-semibold text-white transition hover:bg-orange-700"
              >
                Review Order Preview
              </Link>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
