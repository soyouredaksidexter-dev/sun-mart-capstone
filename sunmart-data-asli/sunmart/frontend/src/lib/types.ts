export type Role = "kasir" | "pengelola_stok" | "pemilik";
export type MovementType = "SALE" | "GOODS_IN" | "ADJUSTMENT" | "INITIAL";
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

export interface SaleOut {
  id: number;
  status: "SUCCESS" | "FAILED";
  total: string;
  items: { product_id: number; name: string; qty: number; stock_after: number }[];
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
}

/** Hasil model AI tim AE (POST /api/restock/ai). */
export type AIStatus = "Kritis" | "Segera restock" | "Aman" | "Cek manual";
export interface AIRestockItem {
  product_id: number;
  sku: string;
  name: string;
  current_stock: number;
  tier: string | null;
  demand_class: string | null;
  forecast_status: string | null;
  forecast_7d: number | null;
  daily_rate: number | null;
  days_left: number | null;
  suggested_order: number | null;
  status: AIStatus;
  summary: string;
  flags: string[];
}
export interface AIRestockOut {
  origin_date: string;
  start_date: string;
  model_version: string | null;
  generated_at: string | null;
  is_forecast_outdated: boolean;
  warning: string | null;
  items: AIRestockItem[];
}
