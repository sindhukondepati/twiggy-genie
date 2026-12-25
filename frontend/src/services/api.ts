import axios, { AxiosError } from "axios";
import type {
  AgentChatResponse,
  AgentToolCallTrace,
  AuthResponse,
  CartPreparationResponse,
  CartResponse,
  DeliveryETAResponse,
  HealthResponse,
  HighValueConfirmationResponse,
  LoginRequest,
  MenuFilters,
  MenuResponse,
  OrderPreviewResponse,
  OrderResponse,
  OrderStatus,
  OrderTrackingResponse,
  ProfilePatchRequest,
  ProfileResponse,
  RestaurantFilters,
  RestaurantListResponse,
  RestaurantResponse,
  SignupRequest,
  UserResponse,
} from "../types/api";

const TOKEN_STORAGE_KEY = "twiggy_genie_token";

type UnauthorizedHandler = () => void;
let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler): void {
  unauthorizedHandler = handler;
}

export function getStoredToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage unavailability
  }
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "";

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  timeout: 30000,
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const status = error.response?.status;
    const url = error.config?.url ?? "";
    const isAuthEndpoint = url.includes("/auth/login") || url.includes("/auth/signup");
    if (status === 401 && !isAuthEndpoint) {
      setStoredToken(null);
      unauthorizedHandler?.();
    }
    return Promise.reject(error);
  }
);

export function extractApiErrorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data as { detail?: unknown; error?: string } | undefined;
    if (typeof data?.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const messages = data.detail
        .map((entry) => {
          if (typeof entry === "object" && entry !== null && "msg" in entry) {
            return String((entry as { msg: unknown }).msg);
          }
          return null;
        })
        .filter((m): m is string => Boolean(m));
      if (messages.length > 0) {
        return messages.join(" ");
      }
    }
    if (typeof data?.error === "string" && data.error.trim()) {
      return data.error;
    }
    if (error.message && error.code === "ECONNABORTED") {
      return "Request timed out. Please try again.";
    }
    if (!error.response) {
      return "Unable to reach the server. Please verify the backend is running.";
    }
  } else if (error instanceof Error && error.message.trim()) {
    return error.message;
  }
  return fallback;
}

// Health
export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health");
  return data;
}

// Auth
export async function signup(payload: SignupRequest): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>("/auth/signup", payload);
  return data;
}

export async function login(payload: LoginRequest): Promise<AuthResponse> {
  const { data } = await apiClient.post<AuthResponse>("/auth/login", payload);
  return data;
}

export async function fetchMe(): Promise<UserResponse> {
  const { data } = await apiClient.get<UserResponse>("/auth/me");
  return data;
}

// Profile
export async function fetchProfile(): Promise<ProfileResponse> {
  const { data } = await apiClient.get<ProfileResponse>("/profile");
  return data;
}

export async function patchProfile(payload: ProfilePatchRequest): Promise<ProfileResponse> {
  const { data } = await apiClient.patch<ProfileResponse>("/profile", payload);
  return data;
}

// Restaurants & Menu
export async function fetchRestaurants(filters: RestaurantFilters = {}): Promise<RestaurantListResponse> {
  const params: Record<string, string | number | boolean> = {};
  if (filters.city) params.city = filters.city;
  if (filters.cuisine) params.cuisine = filters.cuisine;
  if (filters.min_rating !== undefined) params.min_rating = filters.min_rating;
  if (filters.is_open !== undefined) params.is_open = filters.is_open;
  if (filters.search?.trim()) params.search = filters.search.trim();
  params.limit = filters.limit ?? 120;
  params.offset = filters.offset ?? 0;

  const { data } = await apiClient.get<RestaurantListResponse>("/restaurants", { params });
  return data;
}

export async function fetchRestaurant(restaurantId: string): Promise<RestaurantResponse> {
  const { data } = await apiClient.get<RestaurantResponse>(`/restaurants/${encodeURIComponent(restaurantId)}`);
  return data;
}

export async function fetchMenu(restaurantId: string, filters: MenuFilters = {}): Promise<MenuResponse> {
  const params = new URLSearchParams();
  if (filters.veg_type) params.set("veg_type", filters.veg_type);
  if (filters.jain_friendly !== undefined) params.set("jain_friendly", String(filters.jain_friendly));
  if (filters.exclude_allergens?.length) {
    for (const allergen of filters.exclude_allergens) {
      params.append("exclude_allergens", allergen);
    }
  }
  if (filters.min_spice_level !== undefined) params.set("min_spice_level", String(filters.min_spice_level));
  if (filters.max_spice_level !== undefined) params.set("max_spice_level", String(filters.max_spice_level));
  if (filters.min_price !== undefined) params.set("min_price", String(filters.min_price));
  if (filters.max_price !== undefined) params.set("max_price", String(filters.max_price));
  params.set("limit", String(filters.limit ?? 100));
  params.set("offset", String(filters.offset ?? 0));

  const { data } = await apiClient.get<MenuResponse>(
    `/restaurants/${encodeURIComponent(restaurantId)}/menu?${params.toString()}`
  );
  return data;
}

export async function fetchRestaurantEta(
  restaurantId: string,
  dishId?: string
): Promise<DeliveryETAResponse> {
  const params = dishId ? { dish_id: dishId } : undefined;
  const { data } = await apiClient.get<DeliveryETAResponse>(
    `/restaurants/${encodeURIComponent(restaurantId)}/eta`,
    { params }
  );
  return data;
}

// Cart
export async function fetchCart(): Promise<CartResponse> {
  const { data } = await apiClient.get<CartResponse>("/cart");
  return data;
}

export async function addCartItem(dishId: string, quantity = 1): Promise<CartResponse> {
  const { data } = await apiClient.post<CartResponse>("/cart/items", {
    dish_id: dishId,
    quantity,
  });
  return data;
}

export async function updateCartItem(itemId: string, quantity: number): Promise<CartResponse> {
  const { data } = await apiClient.patch<CartResponse>(`/cart/items/${encodeURIComponent(itemId)}`, {
    quantity,
  });
  return data;
}

export async function removeCartItem(itemId: string): Promise<CartResponse> {
  const { data } = await apiClient.delete<CartResponse>(`/cart/items/${encodeURIComponent(itemId)}`);
  return data;
}

export async function validateCart(): Promise<CartPreparationResponse> {
  const { data } = await apiClient.post<CartPreparationResponse>("/cart/validate");
  return data;
}

// Orders
export async function createOrderPreview(): Promise<OrderPreviewResponse> {
  const { data } = await apiClient.post<OrderPreviewResponse>("/orders/preview");
  return data;
}

export async function confirmHighValueOrder(
  confirmationId: string
): Promise<HighValueConfirmationResponse> {
  const { data } = await apiClient.post<HighValueConfirmationResponse>(
    "/orders/confirm-high-value",
    { confirmation_id: confirmationId }
  );
  return data;
}

export async function placeOrder(
  confirmationId: string,
  notes?: string,
  highValueConfirmationId?: string
): Promise<OrderResponse> {
  const payload: {
    confirmation_id: string;
    notes?: string;
    high_value_confirmation_id?: string;
  } = { confirmation_id: confirmationId };
  if (notes?.trim()) payload.notes = notes.trim();
  if (highValueConfirmationId?.trim()) {
    payload.high_value_confirmation_id = highValueConfirmationId.trim();
  }
  const { data } = await apiClient.post<OrderResponse>("/orders", payload);
  return data;
}

export async function fetchOrders(): Promise<OrderResponse[]> {
  const { data } = await apiClient.get<OrderResponse[]>("/orders");
  return data;
}

export async function fetchOrder(orderId: string): Promise<OrderResponse> {
  const { data } = await apiClient.get<OrderResponse>(`/orders/${encodeURIComponent(orderId)}`);
  return data;
}

export async function fetchOrderTracking(orderId: string): Promise<OrderTrackingResponse> {
  const { data } = await apiClient.get<OrderTrackingResponse>(
    `/orders/${encodeURIComponent(orderId)}/tracking`
  );
  return data;
}

export async function advanceOrderStatus(
  orderId: string,
  targetStatus?: OrderStatus
): Promise<OrderTrackingResponse> {
  const body = targetStatus ? { target_status: targetStatus } : undefined;
  const { data } = await apiClient.post<OrderTrackingResponse>(
    `/orders/${encodeURIComponent(orderId)}/status/advance`,
    body
  );
  return data;
}

export async function cancelOrder(orderId: string, reason?: string): Promise<OrderResponse> {
  const body = reason?.trim() ? { reason: reason.trim() } : undefined;
  const { data } = await apiClient.post<OrderResponse>(
    `/orders/${encodeURIComponent(orderId)}/cancel`,
    body
  );
  return data;
}

// AI Genie Agent
export async function sendAgentChat(
  message: string,
  conversationId?: string | null
): Promise<AgentChatResponse> {
  const payload: { message: string; conversation_id?: string } = { message };
  if (conversationId) payload.conversation_id = conversationId;
  const { data } = await apiClient.post<AgentChatResponse>("/agent/chat", payload);
  return data;
}

export interface StreamMetaEvent {
  conversation_id: string;
  requires_confirmation: boolean;
  confirmation_id: string | null;
  requires_high_value_confirmation: boolean;
  guardrail_events: string[];
}

export interface AgentStreamCallbacks {
  onMeta?: (meta: StreamMetaEvent) => void;
  onToolCall?: (trace: AgentToolCallTrace) => void;
  onToken?: (chunk: string) => void;
  onDone?: (response: AgentChatResponse) => void;
  onError?: (message: string, statusCode?: number) => void;
  onIncomplete?: () => void;
}

export interface StreamAgentChatOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export const DEFAULT_CHAT_STREAM_TIMEOUT_MS = 90_000;

export async function streamAgentChat(
  message: string,
  conversationId: string | null | undefined,
  callbacks: AgentStreamCallbacks,
  options: StreamAgentChatOptions = {}
): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const body: { message: string; conversation_id?: string } = { message };
  if (conversationId) body.conversation_id = conversationId;

  const controller = new AbortController();
  const externalSignal = options.signal;
  let timedOut = false;

  const onExternalAbort = () => {
    controller.abort();
  };
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timeoutMs = options.timeoutMs ?? DEFAULT_CHAT_STREAM_TIMEOUT_MS;
  const timeoutId = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
  let sawDone = false;
  let sawError = false;

  try {
    const response = await fetch(`${apiBaseUrl}/agent/chat/stream`, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
      signal: controller.signal,
    });

    if (response.status === 401) {
      setStoredToken(null);
      unauthorizedHandler?.();
      throw new Error("Your session has expired. Please sign in again.");
    }

    if (!response.ok) {
      let messageText = `Request failed (${response.status}).`;
      try {
        const errJson = (await response.json()) as { detail?: string };
        if (errJson?.detail) messageText = errJson.detail;
      } catch {
        // Keep fallback message
      }
      throw new Error(messageText);
    }

    if (!response.body) {
      throw new Error("Streaming response body is unavailable.");
    }

    reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    const processBlock = (block: string) => {
      if (controller.signal.aborted) return;
      const lines = block.split("\n");
      let eventName = "message";
      const dataLines: string[] = [];
      for (const rawLine of lines) {
        const line = rawLine.trimEnd();
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) return;
      const rawData = dataLines.join("\n");
      try {
        const parsed = JSON.parse(rawData);
        if (eventName === "meta") {
          callbacks.onMeta?.(parsed as StreamMetaEvent);
        } else if (eventName === "tool_call") {
          callbacks.onToolCall?.(parsed as AgentToolCallTrace);
        } else if (eventName === "token") {
          callbacks.onToken?.(String((parsed as { text?: string }).text ?? ""));
        } else if (eventName === "done") {
          sawDone = true;
          callbacks.onDone?.(parsed as AgentChatResponse);
        } else if (eventName === "error") {
          sawError = true;
          const errObj = parsed as { error?: string; status_code?: number };
          callbacks.onError?.(errObj.error ?? "Assistant stream error.", errObj.status_code);
        }
      } catch {
        // Ignore malformed SSE frame
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done || controller.signal.aborted) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let sepIndex = buffer.indexOf("\n\n");
      while (sepIndex !== -1) {
        const block = buffer.slice(0, sepIndex);
        buffer = buffer.slice(sepIndex + 2);
        if (block.trim()) {
          processBlock(block);
        }
        sepIndex = buffer.indexOf("\n\n");
      }
    }
    if (!controller.signal.aborted && buffer.trim()) {
      processBlock(buffer);
    }
    if (!controller.signal.aborted && !sawDone && !sawError) {
      callbacks.onIncomplete?.();
    }
  } catch (err) {
    if (timedOut) {
      throw new Error("Assistant response timed out. Please try again.");
    }
    if (externalSignal?.aborted) {
      const abortErr = new Error("Stream aborted.");
      abortErr.name = "AbortError";
      throw abortErr;
    }
    throw err;
  } finally {
    window.clearTimeout(timeoutId);
    if (externalSignal) {
      externalSignal.removeEventListener("abort", onExternalAbort);
    }
    if (reader) {
      if (controller.signal.aborted) {
        void reader.cancel().catch(() => undefined);
      }
      try {
        reader.releaseLock();
      } catch {
        // Already released
      }
    }
  }
}
