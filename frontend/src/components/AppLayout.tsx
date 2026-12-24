import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  LogOut,
  Menu,
  Package,
  ShoppingBag,
  Sparkles,
  Store,
  User,
  X,
} from "lucide-react";
import { useAuthStore } from "../store/useAuthStore";
import { useCartStore } from "../store/useCartStore";
import { useChatStore } from "../store/useChatStore";
import { CartDrawer } from "./CartDrawer";

const NAV_ITEMS = [
  { to: "/", label: "Genie Chat", icon: Sparkles, end: true },
  { to: "/restaurants", label: "Restaurants", icon: Store, end: false },
  { to: "/orders", label: "Orders", icon: Package, end: false },
  { to: "/profile", label: "Profile", icon: User, end: false },
];

export function AppLayout() {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);
  const cart = useCartStore((s) => s.cart);
  const refreshCart = useCartStore((s) => s.refreshCart);
  const resetCart = useCartStore((s) => s.reset);
  const resetChat = useChatStore((s) => s.resetConversation);

  const [cartOpen, setCartOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    void refreshCart();
  }, [refreshCart]);

  const handleLogout = () => {
    logout();
    resetCart();
    resetChat();
    navigate("/login", { replace: true });
  };

  const itemCount = cart?.item_count ?? 0;

  return (
    <div className="flex min-h-screen flex-col bg-stone-50">
      <header className="sticky top-0 z-40 border-b border-stone-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <div className="flex items-center gap-6">
            <NavLink to="/" className="flex items-center gap-2 font-extrabold tracking-tight text-stone-900">
              <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm">
                <Sparkles className="h-4 w-4" />
              </span>
              <span className="text-lg">Twiggy Genie</span>
            </NavLink>

            <nav className="hidden items-center gap-1 md:flex" aria-label="Primary">
              {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    `inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                      isActive
                        ? "bg-orange-50 text-orange-700"
                        : "text-stone-600 hover:bg-stone-100 hover:text-stone-900"
                    }`
                  }
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {user && (
              <span className="hidden text-sm font-medium text-stone-600 lg:inline">
                {user.full_name}
              </span>
            )}

            <button
              type="button"
              onClick={() => setCartOpen(true)}
              aria-label={`Open cart (${itemCount} items)`}
              className="relative inline-flex items-center gap-1.5 rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm font-medium text-stone-800 transition hover:border-orange-300 hover:bg-orange-50"
            >
              <ShoppingBag className="h-4 w-4 text-orange-600" />
              <span className="hidden sm:inline">Cart</span>
              {itemCount > 0 && (
                <span className="inline-flex h-5 min-w-[1.25rem] items-center justify-center rounded-full bg-orange-600 px-1 text-xs font-bold text-white">
                  {itemCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={handleLogout}
              aria-label="Sign out"
              className="hidden items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-stone-600 transition hover:bg-stone-100 hover:text-stone-900 md:inline-flex"
            >
              <LogOut className="h-4 w-4" />
              Sign out
            </button>

            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label="Toggle navigation menu"
              className="rounded-lg p-2 text-stone-600 hover:bg-stone-100 md:hidden"
            >
              {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <nav className="border-t border-stone-200 bg-white px-4 py-3 md:hidden" aria-label="Mobile navigation">
            <div className="flex flex-col gap-1">
              {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `inline-flex items-center gap-2 rounded-lg px-3 py-2.5 text-sm font-medium ${
                      isActive ? "bg-orange-50 text-orange-700" : "text-stone-700 hover:bg-stone-100"
                    }`
                  }
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </NavLink>
              ))}
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm font-medium text-stone-700 hover:bg-stone-100"
              >
                <LogOut className="h-4 w-4" />
                Sign out
              </button>
            </div>
          </nav>
        )}
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        <Outlet />
      </main>

      <CartDrawer isOpen={cartOpen} onClose={() => setCartOpen(false)} />
    </div>
  );
}
