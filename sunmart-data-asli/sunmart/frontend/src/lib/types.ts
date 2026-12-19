export type Role = "kasir" | "pengelola_stok" | "pemilik";
export type MovementType = "SALE" | "GOODS_IN" | "GOODS_OUT" | "ADJUSTMENT" | "INITIAL";
export type Priority = "Kritis" | "Segera restock" | "Aman";
export type StockStatus = "minus" | "menipis" | "aman";

export interface User {
  id: number;
  username: string;
  name: string;
  role: Role;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface Product {
  id: number;
  sku: string;
  barcode: string | null;
  name: string;
  category: string;
  price: string;
  min_stock: number;
  current_stock: number;
  last_opname_at: string | null;
  unresolved_diff: number | null;
  is_active: boolean;
}

export interface StockItem extends Product {
  status: StockStatus;
  needs_verification: boolean;
}

export type PaymentMethod = "TUNAI" | "QRIS";
export interface SaleOut {
  id: number;
  status: "SUCCESS" | "FAILED";
  total: string;
  payment_method: PaymentMethod;
  amount_paid: string | null;
  change_amount: string | null;
  created_at: string;
  cashier: string;
  items: { product_id: number; name: string; qty: number; unit_price: string; subtotal: string; stock_after: number }[];
  warnings: string[];
}

export interface Movement {
  id: number;
  created_at: string;
  type: MovementType;
  product_id: number;
  sku: string;
  product_name: string;
  quantity_change: number;
  stock_after: number;
  user: string;
  note: string | null;
}

export interface Recommendation {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  current_stock: number;
  min_stock: number;
  avg_daily_sales: number;
  days_left: number | null;
  priority: Priority;
  suggested_qty: number;
  needs_verification: boolean;
  verification_reasons: string[];
}

export interface RecommendationPage extends Page<Recommendation> {
  counts: Record<Priority, number>;
  assumptions: {
    forecast_window_days: number;
    priority_critical_days: number;
    priority_soon_days: number;
    restock_cover_days: number;
    sales_data_until: string | null;
  };
  note: string;
}

export interface CheckItem {
  product_id: number;
  sku: string;
  name: string;
  current_stock: number;
  unresolved_diff: number | null;
  reasons: string[];
}

export interface Dashboard {
  needs_check: number;
  needs_restock: number;
  stock_safe: number;
  total_products: number;
  check_items: CheckItem[];
  restock_items: Recommendation[];
  ai_origin_date: string | null;
  ai_not_calculated: number;
}

export interface Category {
  id: number;
  name: string;
  description: string | null;
  product_count: number;
  active_product_count: number;
}

/** Rekomendasi restock dari model AI tim AE (GET /api/restock/ai). */
export type AIStatus = "Kritis" | "Segera restock" | "Cek manual" | "Aman" | "Belum dihitung";
export interface AIItem {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  current_stock: number;
  min_stock: number;
  stock_used: number | null;
  stock_changed: boolean;
  needs_verification: boolean;
  verification_reasons: string[];
  status: AIStatus;
  tier: string | null;
  demand_class: string | null;
  forecast_status: string | null;
  forecast_7d: number | null;
  daily_rate: number | null;
  days_left: number | null;
  suggested_order: number | null;
  summary: string;
  flags: string[];
  calculated_at: string | null;
}
export interface AISync {
  origin_date: string | null;
  model_version: string | null;
  total: number;
  done: number;
  started_at: string | null;
  finished_at: string | null;
  warning: string | null;
  is_forecast_outdated: boolean;
  next_offset?: number | null;
  timings?: { forecast?: number; restock?: number; simpan?: number };
}
export interface AIPage extends Page<AIItem> {
  counts: Record<AIStatus, number>;
  sync: AISync;
}

/* Analisis penjualan pemilik (GET /reports/analytics) */
export interface MonthRow {
  month: string;
  units: number;
  transactions: number;
  revenue: string;
  products_sold: number;
}
export interface Analytics {
  month: string | null;
  months: MonthRow[];
  current: MonthRow | null;
  previous: MonthRow | null;
  adjustments_in_month: number;
  top_products: { product_id: number; sku: string; name: string; category: string; units: number; revenue: string }[];
  top_adjusted: { product_id: number; sku: string; name: string; opname: number; goods_out: number; total: number }[];
  adjusted_period: string;
}
