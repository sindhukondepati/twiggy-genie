import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Clock, Loader2, MapPin, Search, Star } from "lucide-react";
import { Alert } from "../components/Alert";
import { extractApiErrorMessage, fetchRestaurantEta, fetchRestaurants } from "../services/api";
import { useAuthStore } from "../store/useAuthStore";
import type { RestaurantResponse } from "../types/api";
import { SUPPORTED_CITIES, SUPPORTED_CUISINES } from "../utils/format";

export function RestaurantsPage() {
  const profileCity = useAuthStore((s) => s.profile?.city ?? "");
  const hasCoords = useAuthStore(
    (s) => s.profile?.delivery_lat !== null && s.profile?.delivery_lng !== null && s.profile?.delivery_lat !== undefined
  );

  const [restaurants, setRestaurants] = useState<RestaurantResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [city, setCity] = useState(profileCity);
  const [cuisine, setCuisine] = useState("");
  const [minRating, setMinRating] = useState("");
  const [availability, setAvailability] = useState<"all" | "open" | "closed">("all");
  const [etaMap, setEtaMap] = useState<Record<string, number | null>>({});

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const res = await fetchRestaurants({
          city: city || undefined,
          cuisine: cuisine || undefined,
          min_rating: minRating ? Number(minRating) : undefined,
          is_open: availability === "all" ? undefined : availability === "open",
          search: search || undefined,
          limit: 120,
        });
        if (!active) return;
        setRestaurants(res.items);
        setTotal(res.total);

        if (hasCoords && res.items.length > 0) {
          const sample = res.items.slice(0, 12);
          const entries = await Promise.all(
            sample.map(async (r) => {
              try {
                const eta = await fetchRestaurantEta(r.id);
                return [r.id, eta.estimated_eta_minutes] as const;
              } catch {
                return [r.id, null] as const;
              }
            })
          );
          if (active) {
            setEtaMap(Object.fromEntries(entries));
          }
        }
      } catch (err) {
        if (!active) return;
        setError(extractApiErrorMessage(err, "Unable to load restaurants."));
      } finally {
        if (active) setIsLoading(false);
      }
    };
    const timer = window.setTimeout(() => void load(), 150);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [city, cuisine, minRating, availability, search, hasCoords]);

  const resetFilters = () => {
    setSearch("");
    setCity("");
    setCuisine("");
    setMinRating("");
    setAvailability("all");
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-stone-900">Restaurants</h1>
          <p className="mt-1 text-sm text-stone-600">
            Browse verified restaurants across 6 cities. Showing {restaurants.length} of {total}.
          </p>
        </div>
        <button
          type="button"
          onClick={resetFilters}
          className="self-start rounded-lg border border-stone-200 bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:bg-stone-100 sm:self-auto"
        >
          Clear filters
        </button>
      </div>

      <section className="grid gap-3 rounded-2xl border border-stone-200 bg-white p-4 shadow-sm sm:grid-cols-2 lg:grid-cols-5">
        <div className="relative lg:col-span-2">
          <label htmlFor="restaurant-search" className="sr-only">
            Search restaurants by name
          </label>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
          <input
            id="restaurant-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by restaurant name..."
            className="w-full rounded-xl border border-stone-300 py-2 pl-9 pr-3 text-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          />
        </div>

        <div>
          <label htmlFor="filter-city" className="sr-only">
            Filter by city
          </label>
          <select
            id="filter-city"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          >
            <option value="">All cities</option>
            {SUPPORTED_CITIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="filter-cuisine" className="sr-only">
            Filter by cuisine
          </label>
          <select
            id="filter-cuisine"
            value={cuisine}
            onChange={(e) => setCuisine(e.target.value)}
            className="w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          >
            <option value="">All cuisines</option>
            {SUPPORTED_CUISINES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div className="flex gap-2">
          <select
            aria-label="Minimum rating"
            value={minRating}
            onChange={(e) => setMinRating(e.target.value)}
            className="w-1/2 rounded-xl border border-stone-300 bg-white px-2.5 py-2 text-sm outline-none focus:border-orange-500"
          >
            <option value="">Rating</option>
            <option value="3.5">3.5+</option>
            <option value="4.0">4.0+</option>
            <option value="4.5">4.5+</option>
          </select>
          <select
            aria-label="Availability"
            value={availability}
            onChange={(e) => setAvailability(e.target.value as "all" | "open" | "closed")}
            className="w-1/2 rounded-xl border border-stone-300 bg-white px-2.5 py-2 text-sm outline-none focus:border-orange-500"
          >
            <option value="all">All</option>
            <option value="open">Open</option>
            <option value="closed">Closed</option>
          </select>
        </div>
      </section>

      {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}

      {isLoading ? (
        <div className="flex items-center justify-center py-20 text-stone-500" role="status">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
          Loading restaurants...
        </div>
      ) : restaurants.length === 0 ? (
        <div className="rounded-2xl border border-stone-200 bg-white p-12 text-center">
          <p className="text-base font-semibold text-stone-800">No restaurants match your filters</p>
          <p className="mt-1 text-sm text-stone-500">Try clearing a filter or searching a different city.</p>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {restaurants.map((restaurant) => {
            const etaMinutes = etaMap[restaurant.id];
            return (
              <Link
                key={restaurant.id}
                to={`/restaurants/${restaurant.id}`}
                className="group flex flex-col justify-between rounded-2xl border border-stone-200 bg-white p-5 shadow-sm transition hover:border-orange-300 hover:shadow-md"
              >
                <div>
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h2 className="text-base font-bold text-stone-900 group-hover:text-orange-700">
                        {restaurant.name}
                      </h2>
                      <p className="mt-0.5 text-xs font-medium text-stone-500">{restaurant.cuisine}</p>
                    </div>
                    <span className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-emerald-50 px-2 py-1 text-xs font-bold text-emerald-700">
                      <Star className="h-3.5 w-3.5 fill-emerald-600 text-emerald-600" />
                      {restaurant.rating.toFixed(1)}
                    </span>
                  </div>

                  <p className="mt-3 line-clamp-2 text-xs text-stone-500">
                    {restaurant.description}
                  </p>
                </div>

                <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-stone-100 pt-3 text-xs text-stone-600">
                  <div className="flex items-center gap-3">
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="h-3.5 w-3.5 text-stone-400" />
                      {restaurant.city}
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5 text-stone-400" />
                      {etaMinutes !== null && etaMinutes !== undefined
                        ? `${etaMinutes} min`
                        : restaurant.open_hours}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-stone-500">
                      {"₹".repeat(restaurant.price_band)}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 font-semibold ${
                        restaurant.is_open
                          ? "bg-emerald-100 text-emerald-800"
                          : "bg-red-100 text-red-700"
                      }`}
                    >
                      {restaurant.is_open ? "Open" : "Closed"}
                    </span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
