import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, Loader2, Package } from "lucide-react";
import { Alert } from "../components/Alert";
import { OrderStatusBadge } from "../components/Badges";
import { extractApiErrorMessage, fetchOrders } from "../services/api";
import type { OrderResponse } from "../types/api";
import { formatDateTime, formatINR } from "../utils/format";

export function OrdersPage() {
  const [orders, setOrders] = useState<OrderResponse[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const data = await fetchOrders();
        if (active) setOrders(data);
      } catch (err) {
        if (active) setError(extractApiErrorMessage(err, "Unable to load orders."));
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-stone-900">Your Orders</h1>
        <p className="mt-1 text-sm text-stone-600">
          Track live status or review past orders.
        </p>
      </div>

      {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}

      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-stone-500" role="status">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
          Loading orders...
        </div>
      ) : orders.length === 0 ? (
        <div className="rounded-2xl border border-stone-200 bg-white p-12 text-center shadow-sm">
          <Package className="mx-auto h-10 w-10 text-stone-300" />
          <p className="mt-3 text-base font-semibold text-stone-800">No orders yet</p>
          <p className="mt-1 text-sm text-stone-500">
            Start a chat with Genie or browse restaurants to place your first order.
          </p>
          <Link
            to="/"
            className="mt-5 inline-block rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-orange-700"
          >
            Ask Twiggy Genie
          </Link>
        </div>
      ) : (
        <ul className="space-y-3">
          {orders.map((order) => (
            <li key={order.id}>
              <Link
                to={`/orders/${order.id}`}
                className="flex items-center justify-between gap-4 rounded-2xl border border-stone-200 bg-white p-5 shadow-sm transition hover:border-orange-300 hover:shadow-md"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2 className="text-base font-bold text-stone-900">
                      {order.restaurant_name ?? order.restaurant_id}
                    </h2>
                    <OrderStatusBadge status={order.status} />
                  </div>
                  <p className="mt-1 truncate text-xs text-stone-500">
                    Order {order.id} · {formatDateTime(order.timestamps.placed_at ?? order.created_at)}
                  </p>
                  <p className="mt-1.5 text-xs text-stone-600">
                    {order.items.map((i) => `${i.quantity}× ${i.dish_name_snapshot}`).join(", ")}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-3">
                  <span className="text-base font-bold text-stone-900">
                    {formatINR(order.total_amount)}
                  </span>
                  <ChevronRight className="h-5 w-5 text-stone-400" />
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
