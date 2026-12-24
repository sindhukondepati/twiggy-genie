import { Flame, Leaf } from "lucide-react";
import type { OrderStatus, VegType } from "../types/api";
import { ORDER_STATUS_LABELS, VEG_TYPE_LABELS } from "../utils/format";

export function VegBadge({ vegType }: { vegType: VegType }) {
  const color =
    vegType === "veg"
      ? "border-emerald-600 text-emerald-700 bg-emerald-50"
      : vegType === "egg"
        ? "border-amber-600 text-amber-700 bg-amber-50"
        : "border-red-600 text-red-700 bg-red-50";
  const dot =
    vegType === "veg" ? "bg-emerald-600" : vegType === "egg" ? "bg-amber-500" : "bg-red-600";
  return (
    <span className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs font-medium ${color}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
      {VEG_TYPE_LABELS[vegType]}
    </span>
  );
}

export function JainBadge() {
  return (
    <span className="inline-flex items-center gap-1 rounded-md border border-teal-200 bg-teal-50 px-1.5 py-0.5 text-xs font-medium text-teal-800">
      <Leaf className="h-3 w-3" />
      Jain
    </span>
  );
}

export function SpiceBadge({ level }: { level: number }) {
  const clamped = Math.max(0, Math.min(5, level));
  if (clamped === 0) {
    return (
      <span className="inline-flex items-center rounded-md bg-stone-100 px-1.5 py-0.5 text-xs font-medium text-stone-600">
        Mild (0/5)
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-0.5 rounded-md bg-orange-50 px-1.5 py-0.5 text-xs font-medium text-orange-700"
      aria-label={`Spice level ${clamped} out of 5`}
    >
      <Flame className="h-3 w-3" />
      {clamped}/5
    </span>
  );
}

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const styleMap: Record<OrderStatus, string> = {
    PLACED: "bg-sky-50 text-sky-700 border-sky-200",
    ACCEPTED: "bg-indigo-50 text-indigo-700 border-indigo-200",
    PREPARING: "bg-amber-50 text-amber-800 border-amber-200",
    OUT_FOR_DELIVERY: "bg-orange-50 text-orange-800 border-orange-200",
    DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
    CANCELLED: "bg-red-50 text-red-700 border-red-200",
  };
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${styleMap[status]}`}>
      {ORDER_STATUS_LABELS[status]}
    </span>
  );
}
