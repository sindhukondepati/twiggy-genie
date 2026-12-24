import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Clock, Loader2, MapPin, Plus, Star } from "lucide-react";
import { Alert } from "../components/Alert";
import { JainBadge, SpiceBadge, VegBadge } from "../components/Badges";
import {
  extractApiErrorMessage,
  fetchMenu,
  fetchRestaurant,
  fetchRestaurantEta,
} from "../services/api";
import { useCartStore } from "../store/useCartStore";
import type { DeliveryETAResponse, DishResponse, RestaurantResponse, VegType } from "../types/api";
import { formatINR, KNOWN_ALLERGENS } from "../utils/format";

export function RestaurantMenuPage() {
  const { restaurantId = "" } = useParams();
  const addItem = useCartStore((s) => s.addItem);

  const [restaurant, setRestaurant] = useState<RestaurantResponse | null>(null);
  const [dishes, setDishes] = useState<DishResponse[]>([]);
  const [eta, setEta] = useState<DeliveryETAResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<{ variant: "success" | "error"; text: string } | null>(null);
  const [addingDishId, setAddingDishId] = useState<string | null>(null);

  // Menu filters
  const [vegType, setVegType] = useState<VegType | "">("");
  const [jainOnly, setJainOnly] = useState(false);
  const [maxSpice, setMaxSpice] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [excludedAllergens, setExcludedAllergens] = useState<string[]>([]);

  useEffect(() => {
    let active = true;
    const loadRestaurant = async () => {
      try {
        const [r, etaRes] = await Promise.all([
          fetchRestaurant(restaurantId),
          fetchRestaurantEta(restaurantId).catch(() => null),
        ]);
        if (!active) return;
        setRestaurant(r);
        setEta(etaRes);
      } catch (err) {
        if (!active) return;
        setError(extractApiErrorMessage(err, "Restaurant not found."));
      }
    };
    void loadRestaurant();
    return () => {
      active = false;
    };
  }, [restaurantId]);

  useEffect(() => {
    let active = true;
    const loadMenu = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const menuRes = await fetchMenu(restaurantId, {
          veg_type: vegType === "" ? undefined : vegType,
          jain_friendly: jainOnly ? true : undefined,
          max_spice_level: maxSpice !== "" ? Number(maxSpice) : undefined,
          max_price: maxPrice !== "" ? Number(maxPrice) : undefined,
          exclude_allergens: excludedAllergens.length > 0 ? excludedAllergens : undefined,
          limit: 100,
        });
        if (!active) return;
        setDishes(menuRes.items);
      } catch (err) {
        if (!active) return;
        setError(extractApiErrorMessage(err, "Failed to load menu."));
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void loadMenu();
    return () => {
      active = false;
    };
  }, [restaurantId, vegType, jainOnly, maxSpice, maxPrice, excludedAllergens]);

  const toggleAllergen = (item: string) => {
    setExcludedAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleAdd = async (dish: DishResponse) => {
    setAddingDishId(dish.id);
    setActionMessage(null);
    try {
      await addItem(dish.id, 1);
      setActionMessage({ variant: "success", text: `Added ${dish.name} to your cart.` });
    } catch (err) {
      setActionMessage({
        variant: "error",
        text: err instanceof Error ? err.message : "Could not add dish to cart.",
      });
    } finally {
      setAddingDishId(null);
    }
  };

  return (
    <div className="space-y-6">
      <Link
        to="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-stone-600 transition hover:text-orange-700"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to restaurants
      </Link>

      {restaurant && (
        <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-2xl font-bold tracking-tight text-stone-900">
                  {restaurant.name}
                </h1>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    restaurant.is_open ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-700"
                  }`}
                >
                  {restaurant.is_open ? "Open" : "Closed"}
                </span>
              </div>
              <p className="mt-1 text-sm text-stone-600">{restaurant.cuisine}</p>
              <div className="mt-3 flex flex-wrap items-center gap-4 text-xs font-medium text-stone-600">
                <span className="inline-flex items-center gap-1">
                  <MapPin className="h-3.5 w-3.5 text-stone-400" />
                  {restaurant.city}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5 text-stone-400" />
                  {restaurant.open_hours}
                </span>
                {eta && eta.coordinates_available && eta.estimated_eta_minutes !== null && (
                  <span className="text-orange-700">
                    Est. delivery: {eta.estimated_eta_minutes} min ({eta.distance_km} km)
                  </span>
                )}
              </div>
            </div>
            <span className="inline-flex items-center gap-1 rounded-xl bg-emerald-50 px-3 py-1.5 text-sm font-bold text-emerald-700">
              <Star className="h-4 w-4 fill-emerald-600 text-emerald-600" />
              {restaurant.rating.toFixed(1)}
            </span>
          </div>
          {!restaurant.is_open && (
            <div className="mt-4">
              <Alert
                variant="warning"
                message="This restaurant is currently closed and cannot accept new items."
              />
            </div>
          )}
        </section>
      )}

      {actionMessage && (
        <Alert
          variant={actionMessage.variant}
          message={actionMessage.text}
          onDismiss={() => setActionMessage(null)}
        />
      )}

      <section className="space-y-3 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <select
            aria-label="Filter by veg type"
            value={vegType}
            onChange={(e) => setVegType(e.target.value as VegType | "")}
            className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-orange-500"
          >
            <option value="">All types</option>
            <option value="veg">Veg only</option>
            <option value="egg">Egg</option>
            <option value="nonveg">Non-Veg</option>
          </select>

          <select
            aria-label="Max spice level"
            value={maxSpice}
            onChange={(e) => setMaxSpice(e.target.value)}
            className="rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-orange-500"
          >
            <option value="">Any spice (0–5)</option>
            <option value="0">Mild only (0)</option>
            <option value="2">Up to 2/5</option>
            <option value="3">Up to 3/5</option>
            <option value="4">Up to 4/5</option>
          </select>

          <input
            type="number"
            min={0}
            aria-label="Maximum price"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            placeholder="Max price (₹)"
            className="rounded-xl border border-stone-300 px-3 py-2 text-sm outline-none focus:border-orange-500"
          />

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-stone-300 px-3 py-2 text-sm font-medium text-stone-700">
            <input
              type="checkbox"
              checked={jainOnly}
              onChange={(e) => setJainOnly(e.target.checked)}
              className="h-4 w-4 rounded border-stone-300 text-orange-600 focus:ring-orange-500"
            />
            Jain-friendly only
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-stone-500">Exclude allergens:</span>
          {KNOWN_ALLERGENS.map((allergen) => {
            const active = excludedAllergens.includes(allergen);
            return (
              <button
                key={allergen}
                type="button"
                aria-pressed={active}
                onClick={() => toggleAllergen(allergen)}
                className={`rounded-full border px-2.5 py-1 text-xs font-medium capitalize transition ${
                  active
                    ? "border-red-600 bg-red-600 text-white"
                    : "border-stone-200 bg-stone-50 text-stone-700 hover:border-stone-300"
                }`}
              >
                {allergen.replace("_", " ")}
              </button>
            );
          })}
        </div>
      </section>

      {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}

      {isLoading ? (
        <div className="flex items-center justify-center py-16 text-stone-500" role="status">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
          Loading menu...
        </div>
      ) : dishes.length === 0 ? (
        <div className="rounded-2xl border border-stone-200 bg-white p-12 text-center">
          <p className="text-sm font-semibold text-stone-800">No dishes match these filters</p>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {dishes.map((dish) => {
            const isAdding = addingDishId === dish.id;
            return (
              <article
                key={dish.id}
                className="flex flex-col justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-sm"
              >
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-bold text-stone-900">{dish.name}</h2>
                      <p className="mt-0.5 text-[11px] font-medium text-stone-400">
                        {dish.id} · {dish.prep_minutes} min prep · ★ {dish.rating.toFixed(1)}
                      </p>
                    </div>
                    <span className="text-base font-bold text-stone-900">
                      {formatINR(dish.price)}
                    </span>
                  </div>

                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <VegBadge vegType={dish.veg_type} />
                    {dish.jain_friendly && <JainBadge />}
                    <SpiceBadge level={dish.spice_level} />
                  </div>

                  {dish.allergens.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center gap-1">
                      <span className="text-[11px] font-medium text-stone-500">Contains:</span>
                      {dish.allergens.map((a) => (
                        <span
                          key={a}
                          className="rounded bg-red-50 px-1.5 py-0.5 text-[11px] font-medium capitalize text-red-700"
                        >
                          {a.replace("_", " ")}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  disabled={isAdding}
                  onClick={() => void handleAdd(dish)}
                  className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-3 py-2 text-sm font-semibold text-orange-700 transition hover:bg-orange-600 hover:text-white disabled:opacity-60"
                >
                  {isAdding ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Plus className="h-4 w-4" />
                  )}
                  Add to Cart
                </button>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
