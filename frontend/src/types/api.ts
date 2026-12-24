export type DietPreference = "veg" | "nonveg" | "jain" | "eggetarian";
export type VegType = "veg" | "egg" | "nonveg";
export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export interface HealthResponse {
  status: string;
  service: string;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserResponse;
}

export interface SignupRequest {
  email: string;
  password: string;
  full_name: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface ProfileResponse {
  id: string;
  user_id: string;
  diet: DietPreference | null;
  allergens: string[];
  city: string | null;
  default_budget: number | null;
  delivery_address: string | null;
  delivery_lat: number | null;
  delivery_lng: number | null;
  created_at: string;
  updated_at: string;
}

export interface ProfilePatchRequest {
  diet?: DietPreference | null;
  allergens?: string[];
  city?: string | null;
  default_budget?: number | null;
  delivery_address?: string | null;
  delivery_lat?: number | null;
  delivery_lng?: number | null;
}

export interface RestaurantResponse {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
}

export interface RestaurantListResponse {
  total: number;
  limit: number;
  offset: number;
  items: RestaurantResponse[];
}

export interface DishResponse {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
}

export interface MenuResponse {
  restaurant_id: string;
  restaurant_name: string;
  is_open: boolean;
  total: number;
  limit: number;
  offset: number;
  items: DishResponse[];
}

export interface DeliveryETAResponse {
  restaurant_id: string;
  coordinates_available: boolean;
  prep_minutes: number | null;
  prep_minutes_basis: string;
  distance_km: number | null;
  travel_minutes: number | null;
  estimated_eta_minutes: number | null;
  note: string | null;
}

export interface CartItemResponse {
  id: string;
  dish_id: string;
  dish_name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface CartResponse {
  id: string;
  user_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  status: string;
  items: CartItemResponse[];
  item_count: number;
  subtotal: number;
  total_amount: number;
  eta: DeliveryETAResponse | null;
  created_at: string;
  updated_at: string;
}

export interface CartPreparationResponse {
  ready_for_order: boolean;
  cart: CartResponse;
}

export interface OrderPreviewItem {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface OrderPreviewResponse {
  confirmation_id: string;
  confirmation_status: string;
  expires_at: string;
  cart_id: string;
  restaurant_id: string;
  restaurant_name: string;
  items: OrderPreviewItem[];
  item_count: number;
  subtotal: number;
  total_amount: number;
  delivery_address: string | null;
  delivery_lat: number | null;
  delivery_lng: number | null;
  eta: DeliveryETAResponse | null;
  requires_high_value_confirmation?: boolean;
  high_value_threshold?: number;
}

export interface HighValueConfirmationResponse {
  confirmation_id: string;
  high_value_confirmation_id: string;
  confirmation_status: string;
  quoted_total: number;
  high_value_threshold: number;
  expires_at: string;
}

export interface OrderItemResponse {
  id: string;
  dish_id: string;
  dish_name_snapshot: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface OrderTimestampsResponse {
  placed_at: string | null;
  accepted_at: string | null;
  preparing_at: string | null;
  out_for_delivery_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
}

export interface OrderResponse {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string | null;
  cart_id: string | null;
  status: OrderStatus;
  total_amount: number;
  delivery_address: string | null;
  delivery_lat: number | null;
  delivery_lng: number | null;
  estimated_eta_minutes: number | null;
  notes: string | null;
  cancellation_reason: string | null;
  is_cancellable: boolean;
  items: OrderItemResponse[];
  timestamps: OrderTimestampsResponse;
  created_at: string;
  updated_at: string;
}

export interface OrderTrackingResponse {
  order_id: string;
  status: OrderStatus;
  next_status: OrderStatus | null;
  is_cancellable: boolean;
  estimated_eta_minutes: number | null;
  cancellation_reason: string | null;
  timestamps: OrderTimestampsResponse;
}

export interface AgentToolCallTrace {
  tool_name: string;
  arguments: Record<string, unknown>;
  status: "ok" | "error" | "blocked" | string;
  error_code: string | null;
}

export interface AgentChatResponse {
  conversation_id: string;
  reply: string;
  tool_calls: AgentToolCallTrace[];
  requires_confirmation: boolean;
  confirmation_id: string | null;
  requires_high_value_confirmation: boolean;
  guardrail_events: string[];
}

export interface RestaurantFilters {
  city?: string;
  cuisine?: string;
  min_rating?: number;
  is_open?: boolean;
  search?: string;
  limit?: number;
  offset?: number;
}

export interface MenuFilters {
  veg_type?: VegType;
  jain_friendly?: boolean;
  exclude_allergens?: string[];
  min_spice_level?: number;
  max_spice_level?: number;
  min_price?: number;
  max_price?: number;
  limit?: number;
  offset?: number;
}
