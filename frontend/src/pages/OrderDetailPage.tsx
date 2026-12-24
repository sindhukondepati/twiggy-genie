import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ArrowLeft, CheckCircle2, Clock, FastForward, Loader2, MapPin, XCircle } from "lucide-react";
import { Alert } from "../components/Alert";
import { OrderStatusBadge } from "../components/Badges";
import {
  advanceOrderStatus,
  cancelOrder,
  extractApiErrorMessage,
  fetchOrder,
} from "../services/api";
import type { OrderResponse, OrderStatus } from "../types/api";
import {
  formatDateTime,
  formatINR,
  ORDER_LIFECYCLE_STEPS,
  ORDER_STATUS_LABELS,
} from "../utils/format";

function getStepTimestamp(order: OrderResponse, status: OrderStatus): string | null {
  switch (status) {
    case "PLACED":
      return order.timestamps.placed_at;
    case "ACCEPTED":
      return order.timestamps.accepted_at;
    case "PREPARING":
      return order.timestamps.preparing_at;
    case "OUT_FOR_DELIVERY":
      return order.timestamps.out_for_delivery_at;
    case "DELIVERED":
      return order.timestamps.delivered_at;
    case "CANCELLED":
      return order.timestamps.cancelled_at;
  }
}

export function OrderDetailPage() {
  const { orderId = "" } = useParams();
  const location = useLocation();
  const justPlaced = Boolean((location.state as { justPlaced?: boolean } | null)?.justPlaced);

  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isWorking, setIsWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(
    justPlaced ? "Order placed successfully! You can track live progress below." : null
  );
  const [cancelReason, setCancelReason] = useState("");
  const [showCancelForm, setShowCancelForm] = useState(false);

  const loadOrder = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const data = await fetchOrder(orderId);
      setOrder(data);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to load order details."));
    } finally {
      setIsLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    void loadOrder();
  }, [loadOrder]);

  const handleAdvance = async () => {
    if (!order) return;
    setIsWorking(true);
    setError(null);
    setSuccess(null);
    try {
      const tracking = await advanceOrderStatus(order.id);
      const updated = await fetchOrder(order.id);
      setOrder(updated);
      setSuccess(`Order status updated to ${ORDER_STATUS_LABELS[tracking.status]}.`);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Could not advance order status."));
    } finally {
      setIsWorking(false);
    }
  };

  const handleCancel = async () => {
    if (!order) return;
    setIsWorking(true);
    setError(null);
    setSuccess(null);
    try {
      const cancelled = await cancelOrder(order.id, cancelReason);
      setOrder(cancelled);
      setShowCancelForm(false);
      setSuccess("Order cancelled.");
    } catch (err) {
      setError(extractApiErrorMessage(err, "Order cannot be cancelled."));
    } finally {
      setIsWorking(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-20 text-stone-500" role="status">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
        Loading order tracking...
      </div>
    );
  }

  if (!order) {
    return (
      <div className="mx-auto max-w-3xl space-y-4">
        <Link to="/orders" className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 hover:text-orange-700">
          <ArrowLeft className="h-4 w-4" />
          Back to orders
        </Link>
        {error && <Alert variant="error" message={error} />}
      </div>
    );
  }

  const currentIdx = ORDER_LIFECYCLE_STEPS.indexOf(order.status);
  const canAdvance = order.status !== "DELIVERED" && order.status !== "CANCELLED";

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <Link
        to="/orders"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 transition hover:text-orange-700"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to orders
      </Link>

      {success && <Alert variant="success" message={success} onDismiss={() => setSuccess(null)} />}
      {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}

      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-bold text-stone-900">
                {order.restaurant_name ?? order.restaurant_id}
              </h1>
              <OrderStatusBadge status={order.status} />
            </div>
            <p className="mt-1 text-xs text-stone-500">Order ID: {order.id}</p>
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-stone-600">
              {order.delivery_address && (
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5 text-orange-600" />
                  {order.delivery_address}
                </span>
              )}
              {order.estimated_eta_minutes !== null && (
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 text-stone-400" />
                  Est. {order.estimated_eta_minutes} min
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {canAdvance && (
              <button
                type="button"
                disabled={isWorking}
                onClick={() => void handleAdvance()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 bg-white px-3.5 py-2 text-xs font-semibold text-stone-800 transition hover:bg-stone-50 disabled:opacity-50"
              >
                {isWorking ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FastForward className="h-3.5 w-3.5" />}
                Advance Status
              </button>
            )}
            {order.is_cancellable && !showCancelForm && (
              <button
                type="button"
                disabled={isWorking}
                onClick={() => setShowCancelForm(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-semibold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
              >
                <XCircle className="h-3.5 w-3.5" />
                Cancel Order
              </button>
            )}
          </div>
        </div>

        {showCancelForm && order.is_cancellable && (
          <div className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4">
            <label htmlFor="cancel-reason" className="block text-xs font-semibold text-red-900">
              Cancellation reason (optional)
            </label>
            <input
              id="cancel-reason"
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="e.g. Ordered by mistake"
              className="mt-1.5 block w-full rounded-lg border border-red-200 bg-white px-3 py-2 text-sm outline-none focus:border-red-400"
            />
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                disabled={isWorking}
                onClick={() => void handleCancel()}
                className="rounded-lg bg-red-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-50"
              >
                Confirm Cancellation
              </button>
              <button
                type="button"
                onClick={() => setShowCancelForm(false)}
                className="rounded-lg border border-stone-300 bg-white px-3.5 py-1.5 text-xs font-semibold text-stone-700"
              >
                Keep Order
              </button>
            </div>
          </div>
        )}

        {/* Lifecycle Progress */}
        {order.status === "CANCELLED" ? (
          <div className="mt-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
            <p className="font-semibold">
              Order cancelled on {formatDateTime(order.timestamps.cancelled_at)}
            </p>
            {order.cancellation_reason && <p className="mt-0.5 text-xs">Reason: {order.cancellation_reason}</p>}
          </div>
        ) : (
          <ol className="mt-6 grid gap-3 sm:grid-cols-5" aria-label="Order lifecycle progress">
            {ORDER_LIFECYCLE_STEPS.map((step, idx) => {
              const reached = currentIdx >= idx;
              const ts = getStepTimestamp(order, step);
              return (
                <li
                  key={step}
                  className={`rounded-xl border p-3 text-xs ${
                    reached
                      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                      : "border-stone-200 bg-stone-50 text-stone-400"
                  }`}
                >
                  <div className="flex items-center gap-1.5 font-semibold">
                    <CheckCircle2
                      className={`h-4 w-4 ${reached ? "text-emerald-600" : "text-stone-300"}`}
                    />
                    <span>{ORDER_STATUS_LABELS[step]}</span>
                  </div>
                  <p className="mt-1 text-[11px]">{formatDateTime(ts)}</p>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-bold text-stone-900">Order Items</h2>
        <ul className="mt-3 divide-y divide-stone-100">
          {order.items.map((item) => (
            <li key={item.id} className="flex items-center justify-between py-3 text-sm">
              <div>
                <p className="font-semibold text-stone-900">{item.dish_name_snapshot}</p>
                <p className="text-xs text-stone-500">
                  {item.quantity} × {formatINR(item.unit_price)}
                </p>
              </div>
              <p className="font-semibold text-stone-900">{formatINR(item.line_total)}</p>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex justify-between border-t border-stone-200 pt-3 text-base font-bold text-stone-900">
          <span>Total</span>
          <span>{formatINR(order.total_amount)}</span>
        </div>
        {order.notes && <p className="mt-3 text-xs text-stone-500">Notes: {order.notes}</p>}
      </section>
    </div>
  );
}
