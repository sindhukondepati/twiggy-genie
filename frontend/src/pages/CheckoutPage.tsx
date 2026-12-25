import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import axios from "axios";
import { Clock, Loader2, MapPin, ShieldAlert, ShoppingBag } from "lucide-react";
import { Alert } from "../components/Alert";
import {
  confirmHighValueOrder,
  createOrderPreview,
  extractApiErrorMessage,
  placeOrder,
} from "../services/api";
import { useCartStore } from "../store/useCartStore";
import { useChatStore } from "../store/useChatStore";
import type { OrderPreviewResponse } from "../types/api";
import { formatDateTime, formatINR } from "../utils/format";

export function CheckoutPage() {
  const navigate = useNavigate();
  const refreshCart = useCartStore((s) => s.refreshCart);
  const clearPendingConfirmation = useChatStore((s) => s.clearPendingConfirmation);

  const [preview, setPreview] = useState<OrderPreviewResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isPlacing, setIsPlacing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [notes, setNotes] = useState("");
  const [confirmedStandard, setConfirmedStandard] = useState(false);
  const [confirmedHighValue, setConfirmedHighValue] = useState(false);

  const loadPreview = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setConfirmedStandard(false);
    setConfirmedHighValue(false);
    try {
      const data = await createOrderPreview();
      setPreview(data);
    } catch (err) {
      setPreview(null);
      setError(extractApiErrorMessage(err, "Unable to generate order preview."));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadPreview();
  }, [loadPreview]);

  const isHighValue = Boolean(preview?.requires_high_value_confirmation);
  const thresholdLabel =
    typeof preview?.high_value_threshold === "number"
      ? formatINR(preview.high_value_threshold)
      : "the high-value threshold";
  const canPlace = Boolean(
    preview && confirmedStandard && (!isHighValue || confirmedHighValue) && !isPlacing
  );

  const handlePlaceOrder = async () => {
    if (!preview || !canPlace) return;
    setIsPlacing(true);
    setError(null);
    try {
      let hvConfirmationId: string | undefined;
      if (isHighValue) {
        const hv = await confirmHighValueOrder(preview.confirmation_id);
        hvConfirmationId = hv.high_value_confirmation_id;
      }
      const order = await placeOrder(preview.confirmation_id, notes, hvConfirmationId);
      await refreshCart();
      clearPendingConfirmation();
      navigate(`/orders/${order.id}`, {
        replace: true,
        state: { justPlaced: true },
      });
    } catch (err) {
      if (axios.isAxiosError(err)) {
        const status = err.response?.status;
        const code = (err.response?.data as { code?: string } | undefined)?.code;
        // Clear stale confirmation only if backend rejected the confirmation itself as expired/used/invalid.
        if (
          (status === 404 || status === 409) &&
          code !== "HIGH_VALUE_CONFIRMATION_REQUIRED" &&
          code !== "HIGH_VALUE_CONFIRMATION_EXPIRED" &&
          code !== "HIGH_VALUE_CONFIRMATION_PRICE_DRIFT"
        ) {
          clearPendingConfirmation();
        }
      }
      setError(extractApiErrorMessage(err, "Could not place order."));
    } finally {
      setIsPlacing(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-20 text-stone-500" role="status">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
        Preparing validated order preview...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">Order Confirmation</h1>
          <p className="mt-1 text-sm text-stone-600">
            Review the server-verified summary below. No order is placed until you explicitly confirm.
          </p>
        </div>
        {preview && (
          <button
            type="button"
            onClick={() => void loadPreview()}
            className="rounded-lg border border-stone-200 bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 hover:bg-stone-100"
          >
            Refresh preview
          </button>
        )}
      </div>

      {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}

      {!preview ? (
        <div className="rounded-2xl border border-stone-200 bg-white p-12 text-center shadow-sm">
          <ShoppingBag className="mx-auto h-10 w-10 text-stone-300" />
          <p className="mt-3 text-base font-semibold text-stone-800">No active order preview</p>
          <p className="mt-1 text-sm text-stone-500">
            Add dishes to your cart first, then return here to confirm your order.
          </p>
          <Link
            to="/restaurants"
            className="mt-5 inline-block rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-orange-700"
          >
            Browse Restaurants
          </Link>
        </div>
      ) : (
        <div className="space-y-5 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4 border-b border-stone-100 pb-4">
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-stone-500">Restaurant</p>
              <h2 className="mt-0.5 text-lg font-bold text-stone-900">{preview.restaurant_name}</h2>
              <p className="mt-1 text-xs text-stone-500">
                Confirmation expires: {formatDateTime(preview.expires_at)}
              </p>
            </div>
            <div className="text-right text-xs text-stone-500">
              {preview.delivery_address && (
                <p className="inline-flex items-center gap-1 font-medium text-stone-700">
                  <MapPin className="h-3.5 w-3.5 text-orange-600" />
                  {preview.delivery_address}
                </p>
              )}
              {preview.eta?.coordinates_available && preview.eta.estimated_eta_minutes !== null && (
                <p className="mt-1 inline-flex items-center gap-1 text-orange-700">
                  <Clock className="h-3.5 w-3.5" />
                  Est. delivery: {preview.eta.estimated_eta_minutes} min
                </p>
              )}
            </div>
          </div>

          <ul className="divide-y divide-stone-100">
            {preview.items.map((item) => (
              <li key={item.dish_id} className="flex items-center justify-between py-3 text-sm">
                <div>
                  <p className="font-semibold text-stone-900">{item.dish_name}</p>
                  <p className="text-xs text-stone-500">
                    {item.quantity} × {formatINR(item.unit_price)}
                  </p>
                </div>
                <p className="font-semibold text-stone-900">{formatINR(item.line_total)}</p>
              </li>
            ))}
          </ul>

          <dl className="space-y-2 border-t border-stone-200 pt-4 text-sm">
            <div className="flex justify-between text-stone-600">
              <dt>Subtotal ({preview.item_count} items)</dt>
              <dd className="font-medium text-stone-900">{formatINR(preview.subtotal)}</dd>
            </div>
            <div className="flex justify-between text-lg font-bold text-stone-900">
              <dt>Final Amount</dt>
              <dd>{formatINR(preview.total_amount)}</dd>
            </div>
          </dl>

          <div>
            <label htmlFor="order-notes" className="block text-sm font-medium text-stone-700">
              Delivery notes (optional)
            </label>
            <textarea
              id="order-notes"
              rows={2}
              maxLength={500}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Any delivery instructions..."
              className="mt-1.5 block w-full rounded-xl border border-stone-300 px-3.5 py-2 text-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
            />
          </div>

          <div className="space-y-3 rounded-xl border border-stone-200 bg-stone-50 p-4">
            <label className="flex cursor-pointer items-start gap-2.5 text-sm text-stone-800">
              <input
                type="checkbox"
                checked={confirmedStandard}
                onChange={(e) => setConfirmedStandard(e.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-stone-300 text-orange-600 focus:ring-orange-500"
              />
              <span>
                I have reviewed the items and final amount of{" "}
                <strong>{formatINR(preview.total_amount)}</strong> and confirm placing this order.
              </span>
            </label>

            {isHighValue && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-3">
                <p className="mb-2 inline-flex items-center gap-1.5 text-xs font-bold text-amber-900">
                  <ShieldAlert className="h-4 w-4" />
                  High-value order protection (total exceeds {thresholdLabel})
                </p>
                <label className="flex cursor-pointer items-start gap-2.5 text-xs font-medium text-amber-950">
                  <input
                    type="checkbox"
                    checked={confirmedHighValue}
                    onChange={(e) => setConfirmedHighValue(e.target.checked)}
                    className="mt-0.5 h-4 w-4 rounded border-amber-400 text-orange-600 focus:ring-orange-500"
                  />
                  <span>
                    I provide my additional explicit approval to place this order above{" "}
                    {thresholdLabel}.
                  </span>
                </label>
              </div>
            )}
          </div>

          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
            <Link
              to="/restaurants"
              className="rounded-xl border border-stone-300 bg-white px-5 py-2.5 text-center text-sm font-semibold text-stone-700 hover:bg-stone-50"
            >
              Keep browsing
            </Link>
            <button
              type="button"
              disabled={!canPlace}
              onClick={() => void handlePlaceOrder()}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-orange-600 px-6 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-orange-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isPlacing && <Loader2 className="h-4 w-4 animate-spin" />}
              Place Order · {formatINR(preview.total_amount)}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
