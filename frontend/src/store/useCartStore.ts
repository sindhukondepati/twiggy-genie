import { create } from "zustand";
import {
  addCartItem,
  extractApiErrorMessage,
  fetchCart,
  removeCartItem,
  updateCartItem,
} from "../services/api";
import type { CartResponse } from "../types/api";
import { registerSessionReset } from "./sessionReset";

interface CartState {
  cart: CartResponse | null;
  isLoading: boolean;
  error: string | null;
  refreshCart: () => Promise<void>;
  addItem: (dishId: string, quantity?: number) => Promise<CartResponse>;
  updateQuantity: (itemId: string, quantity: number) => Promise<CartResponse>;
  removeItem: (itemId: string) => Promise<CartResponse>;
  clearError: () => void;
  reset: () => void;
}

export const useCartStore = create<CartState>((set) => ({
  cart: null,
  isLoading: false,
  error: null,

  refreshCart: async () => {
    set({ isLoading: true, error: null });
    try {
      const cart = await fetchCart();
      set({ cart, isLoading: false });
    } catch (err) {
      set({ isLoading: false, error: extractApiErrorMessage(err, "Failed to load cart.") });
    }
  },

  addItem: async (dishId, quantity = 1) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await addCartItem(dishId, quantity);
      set({ cart, isLoading: false, error: null });
      return cart;
    } catch (err) {
      const message = extractApiErrorMessage(err, "Could not add item to cart.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  updateQuantity: async (itemId, quantity) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await updateCartItem(itemId, quantity);
      set({ cart, isLoading: false, error: null });
      return cart;
    } catch (err) {
      const message = extractApiErrorMessage(err, "Could not update item quantity.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  removeItem: async (itemId) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await removeCartItem(itemId);
      set({ cart, isLoading: false, error: null });
      return cart;
    } catch (err) {
      const message = extractApiErrorMessage(err, "Could not remove item from cart.");
      set({ isLoading: false, error: message });
      throw new Error(message);
    }
  },

  clearError: () => set({ error: null }),
  reset: () => set({ cart: null, isLoading: false, error: null }),
}));

registerSessionReset(() => {
  useCartStore.getState().reset();
});
