import { useEffect, useState, type FormEvent } from "react";
import { Loader2, Save } from "lucide-react";
import { Alert } from "../components/Alert";
import { extractApiErrorMessage, fetchProfile, patchProfile } from "../services/api";
import { useAuthStore } from "../store/useAuthStore";
import type { DietPreference } from "../types/api";
import { DIET_LABELS, KNOWN_ALLERGENS, SUPPORTED_CITIES } from "../utils/format";

const DIET_OPTIONS: DietPreference[] = ["veg", "nonveg", "jain", "eggetarian"];

export function ProfilePage() {
  const user = useAuthStore((s) => s.user);
  const setStoreProfile = useAuthStore((s) => s.setProfile);

  const [diet, setDiet] = useState<DietPreference | "">("");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState("");
  const [defaultBudget, setDefaultBudget] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [deliveryLat, setDeliveryLat] = useState("");
  const [deliveryLng, setDeliveryLng] = useState("");

  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const data = await fetchProfile();
        if (!active) return;
        setStoreProfile(data);
        setDiet(data.diet ?? "");
        setAllergens(data.allergens ?? []);
        setCity(data.city ?? "");
        setDefaultBudget(data.default_budget !== null ? String(data.default_budget) : "");
        setDeliveryAddress(data.delivery_address ?? "");
        setDeliveryLat(data.delivery_lat !== null ? String(data.delivery_lat) : "");
        setDeliveryLng(data.delivery_lng !== null ? String(data.delivery_lng) : "");
      } catch (err) {
        if (!active) return;
        setError(extractApiErrorMessage(err, "Unable to load profile."));
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [setStoreProfile]);

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]
    );
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const hasLat = deliveryLat.trim() !== "";
    const hasLng = deliveryLng.trim() !== "";
    if (hasLat !== hasLng) {
      setError("Please provide both latitude and longitude, or leave both blank.");
      return;
    }

    const budgetNum = defaultBudget.trim() !== "" ? Number(defaultBudget) : null;
    if (budgetNum !== null && (!Number.isInteger(budgetNum) || budgetNum <= 0)) {
      setError("Default budget must be a positive whole number.");
      return;
    }

    setIsSaving(true);
    try {
      const updated = await patchProfile({
        diet: diet === "" ? null : diet,
        allergens,
        city: city.trim() || null,
        default_budget: budgetNum,
        delivery_address: deliveryAddress.trim() || null,
        delivery_lat: hasLat ? Number(deliveryLat) : null,
        delivery_lng: hasLng ? Number(deliveryLng) : null,
      });
      setStoreProfile(updated);
      setSuccess("Profile preferences saved. Genie will enforce these on future requests.");
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to save profile."));
    } finally {
      setIsSaving(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-20 text-stone-500" role="status">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-orange-600" />
        Loading profile...
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-stone-900">Your Profile</h1>
        <p className="mt-1 text-sm text-stone-600">
          Dietary, allergen, and budget rules are strictly enforced by the backend and Genie agent.
        </p>
      </div>

      <section className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-stone-500">Account</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-medium text-stone-500">Full Name</p>
            <p className="mt-1 text-sm font-semibold text-stone-900">{user?.full_name ?? "—"}</p>
          </div>
          <div>
            <p className="text-xs font-medium text-stone-500">Email</p>
            <p className="mt-1 text-sm font-semibold text-stone-900">{user?.email ?? "—"}</p>
          </div>
        </div>
      </section>

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="space-y-6 rounded-2xl border border-stone-200 bg-white p-6 shadow-sm"
      >
        {error && <Alert variant="error" message={error} onDismiss={() => setError(null)} />}
        {success && <Alert variant="success" message={success} onDismiss={() => setSuccess(null)} />}

        <div>
          <label htmlFor="profile-diet" className="block text-sm font-semibold text-stone-900">
            Diet preference
          </label>
          <select
            id="profile-diet"
            value={diet}
            onChange={(e) => setDiet(e.target.value as DietPreference | "")}
            className="mt-1.5 block w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          >
            <option value="">No restriction</option>
            {DIET_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {DIET_LABELS[opt]}
              </option>
            ))}
          </select>
        </div>

        <fieldset>
          <legend className="text-sm font-semibold text-stone-900">Excluded allergens</legend>
          <p className="mt-0.5 text-xs text-stone-500">
            Dishes containing any selected allergen will be blocked from your cart.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {KNOWN_ALLERGENS.map((item) => {
              const selected = allergens.includes(item);
              return (
                <button
                  key={item}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleAllergen(item)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold capitalize transition ${
                    selected
                      ? "border-red-600 bg-red-600 text-white"
                      : "border-stone-300 bg-white text-stone-700 hover:border-stone-400"
                  }`}
                >
                  {item.replace("_", " ")}
                </button>
              );
            })}
          </div>
        </fieldset>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="profile-city" className="block text-sm font-semibold text-stone-900">
              City
            </label>
            <select
              id="profile-city"
              value={city}
              onChange={(e) => setCity(e.target.value)}
              className="mt-1.5 block w-full rounded-xl border border-stone-300 bg-white px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
            >
              <option value="">Select city</option>
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="profile-budget" className="block text-sm font-semibold text-stone-900">
              Default budget (₹)
            </label>
            <input
              id="profile-budget"
              type="number"
              min={1}
              step={1}
              value={defaultBudget}
              onChange={(e) => setDefaultBudget(e.target.value)}
              placeholder="e.g. 500"
              className="mt-1.5 block w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
            />
          </div>
        </div>

        <div>
          <label htmlFor="profile-address" className="block text-sm font-semibold text-stone-900">
            Delivery address
          </label>
          <textarea
            id="profile-address"
            rows={2}
            value={deliveryAddress}
            onChange={(e) => setDeliveryAddress(e.target.value)}
            placeholder="Street, area, landmark"
            className="mt-1.5 block w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
          />
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="profile-lat" className="block text-sm font-semibold text-stone-900">
              Latitude (optional)
            </label>
            <input
              id="profile-lat"
              type="number"
              step="any"
              value={deliveryLat}
              onChange={(e) => setDeliveryLat(e.target.value)}
              placeholder="12.9716"
              className="mt-1.5 block w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
            />
          </div>
          <div>
            <label htmlFor="profile-lng" className="block text-sm font-semibold text-stone-900">
              Longitude (optional)
            </label>
            <input
              id="profile-lng"
              type="number"
              step="any"
              value={deliveryLng}
              onChange={(e) => setDeliveryLng(e.target.value)}
              placeholder="77.5946"
              className="mt-1.5 block w-full rounded-xl border border-stone-300 px-3.5 py-2.5 text-sm text-stone-900 shadow-sm outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/20"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSaving}
            className="inline-flex items-center gap-2 rounded-xl bg-orange-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-orange-700 disabled:opacity-60"
          >
            {isSaving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            Save Profile
          </button>
        </div>
      </form>
    </div>
  );
}
