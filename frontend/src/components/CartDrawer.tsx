import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Clock, Loader2, Minus, Plus, ShoppingBag, Trash2, X } from "lucide-react";
import { useCartStore } from "../store/useCartStore";
import { formatINR } from "../utils/format";
import { Alert } from "./Alert";

interface CartDrawerProps {
  isOpen: boolean;
  onClose: () => void;
}

export function CartDrawer({ isOpen, onClose }: CartDrawerProps) {
  const navigate = useNavigate();
  const { cart, isLoading, error, updateQuantity, removeItem, clearError } = useCartStore();
  const [busyItemId, setBusyItemId] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleQuantityChange = async (itemId: string, nextQty: number) => {
    setBusyItemId(itemId);
    try {
      if (nextQty <= 0) {
        await removeItem(itemId);
      } else {
        await updateQuantity(itemId, nextQty);
      }
    } catch {
      // Error displayed via store error state
    } finally {
      setBusyItemId(null);
    }
  };

  const handleRemove = async (itemId: string) => {
    setBusyItemId(itemId);
    try {
      await removeItem(itemId);
    } catch {
      // Error displayed via store error state
    } finally {
      setBusyItemId(null);
    }
  };

  const hasItems = Boolean(cart && cart.items.length > 0);

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Shopping cart">
      <div className="fixed inset-0 bg-stone-900/40 backdrop-blur-[1px]" onClick={onClose} />
      <aside className="relative z-10 flex h-full w-full max-w-md flex-col bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 px-5 py-4">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-5 w-5 text-orange-600" />
            <h2 className="text-lg font-bold text-stone-900">Your Cart</h2>
            {cart && cart.item_count > 0 && (
              <span className="rounded-full bg-orange-100 px-2 py-0.5 text-xs font-semibold text-orange-700">
                {cart.item_count}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close cart"
            className="rounded-lg p-1.5 text-stone-500 transition hover:bg-stone-100 hover:text-stone-900"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-4">
          {error && (
            <div className="mb-4">
              <Alert variant="error" message={error} onDismiss={clearError} />
            </div>
          )}

          {isLoading && !cart ? (
            <div className="flex items-center justify-center py-12 text-stone-500">
              <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
              Loading cart...
            </div>
          ) : !hasItems ? (
            <div className="flex flex-col items-center justify-center py-16 text-center">
              <ShoppingBag className="h-10 w-10 text-stone-300" />
              <p className="mt-3 text-sm font-semibold text-stone-700">Your cart is empty</p>
              <p className="mt-1 max-w-xs text-xs text-stone-500">
                Ask Twiggy Genie to find a meal or browse restaurants to add dishes.
              </p>
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate("/restaurants");
                }}
                className="mt-5 rounded-lg bg-orange-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-orange-700"
              >
                Browse Restaurants
              </button>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="rounded-xl border border-stone-200 bg-stone-50 px-4 py-3">
                <p className="text-xs font-medium uppercase tracking-wide text-stone-500">Restaurant</p>
                <div className="mt-0.5 flex items-center justify-between gap-2">
                  <p className="font-semibold text-stone-900">{cart?.restaurant_name ?? cart?.restaurant_id}</p>
                  {cart?.restaurant_is_open === false && (
                    <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-700">
                      Closed
                    </span>
                  )}
                </div>
                {cart?.eta && cart.eta.coordinates_available && cart.eta.estimated_eta_minutes !== null && (
                  <p className="mt-1 inline-flex items-center gap-1 text-xs text-stone-600">
                    <Clock className="h-3.5 w-3.5 text-orange-600" />
                    Est. {cart.eta.estimated_eta_minutes} min
                    {cart.eta.distance_km !== null ? ` · ${cart.eta.distance_km} km` : ""}
                  </p>
                )}
              </div>

              <ul className="divide-y divide-stone-100">
                {cart?.items.map((item) => {
                  const busy = busyItemId === item.id;
                  return (
                    <li key={item.id} className="flex items-start justify-between gap-3 py-3.5">
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-semibold text-stone-900">{item.dish_name}</p>
                        <p className="mt-0.5 text-xs text-stone-500">
                          {formatINR(item.unit_price)} each
                        </p>
                      </div>
                      <div className="flex flex-col items-end gap-1.5">
                        <p className="text-sm font-semibold text-stone-900">{formatINR(item.line_total)}</p>
                        <div className="flex items-center gap-1">
                          <div className="inline-flex items-center rounded-lg border border-stone-200 bg-white">
                            <button
                              type="button"
                              disabled={busy}
                              aria-label={`Decrease quantity for ${item.dish_name}`}
                              onClick={() => void handleQuantityChange(item.id, item.quantity - 1)}
                              className="p-1.5 text-stone-600 transition hover:bg-stone-100 disabled:opacity-40"
                            >
                              <Minus className="h-3.5 w-3.5" />
                            </button>
                            <span className="min-w-[1.75rem] text-center text-xs font-semibold text-stone-900">
                              {busy ? <Loader2 className="mx-auto h-3 w-3 animate-spin" /> : item.quantity}
                            </span>
                            <button
                              type="button"
                              disabled={busy || item.quantity >= 100}
                              aria-label={`Increase quantity for ${item.dish_name}`}
                              onClick={() => void handleQuantityChange(item.id, item.quantity + 1)}
                              className="p-1.5 text-stone-600 transition hover:bg-stone-100 disabled:opacity-40"
                            >
                              <Plus className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          <button
                            type="button"
                            disabled={busy}
                            aria-label={`Remove ${item.dish_name}`}
                            onClick={() => void handleRemove(item.id)}
                            className="rounded-lg p-1.5 text-stone-400 transition hover:bg-red-50 hover:text-red-600 disabled:opacity-40"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>

        {hasItems && cart && (
          <div className="border-t border-stone-200 bg-stone-50 px-5 py-4">
            <dl className="space-y-1.5 text-sm">
              <div className="flex justify-between text-stone-600">
                <dt>Subtotal</dt>
                <dd className="font-medium text-stone-900">{formatINR(cart.subtotal)}</dd>
              </div>
              <div className="flex justify-between border-t border-stone-200 pt-2 text-base font-bold text-stone-900">
                <dt>Total</dt>
                <dd>{formatINR(cart.total_amount)}</dd>
              </div>
            </dl>
            <button
              type="button"
              onClick={() => {
                onClose();
                navigate("/checkout");
              }}
              className="mt-4 w-full rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-orange-700"
            >
              Review Order Preview
            </button>
          </div>
        )}
      </aside>
    </div>
  );
}
