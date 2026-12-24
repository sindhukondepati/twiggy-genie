import type { DietPreference, OrderStatus, VegType } from "../types/api";

export const HIGH_VALUE_THRESHOLD = 2000;

export function formatINR(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const DIET_LABELS: Record<DietPreference, string> = {
  veg: "Vegetarian",
  nonveg: "Non-Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
};

export const VEG_TYPE_LABELS: Record<VegType, string> = {
  veg: "Veg",
  egg: "Egg",
  nonveg: "Non-Veg",
};

export const TOOL_ACTIVITY_LABELS: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Fetching menu",
  add_to_cart: "Adding item to cart",
  view_cart: "Checking your cart",
  preview_order: "Preparing order preview",
  place_order: "Placing order",
  track_order: "Tracking order",
  cancel_order: "Cancelling order",
};

export function getToolActivityLabel(toolName: string): string {
  return TOOL_ACTIVITY_LABELS[toolName] ?? toolName.replace(/_/g, " ");
}

export const ORDER_LIFECYCLE_STEPS: OrderStatus[] = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "Out for Delivery",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Chennai",
  "Pune",
];

export const SUPPORTED_CUISINES = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Seafood",
  "Desserts",
];

export const KNOWN_ALLERGENS = [
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
];
