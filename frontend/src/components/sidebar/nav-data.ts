import {
  Activity,
  BarChart4,
  ContactRound,
  HeartPulse,
  Home,
  LayoutDashboard,
  LogIn,
  Scale,
  Settings,
  Settings2,
  Sparkles,
  User as UserIcon,
  type LucideIcon,
} from 'lucide-react';

export interface NavItem {
  title: string;
  url: string;
  icon: LucideIcon;
}

export interface NavSectionData {
  groupLabel: string;
  items: NavItem[];
}

/**
 * **Nguồn dữ liệu điều hướng duy nhất** — dùng chung cho sidebar (`nav-main`),
 * dropdown "Điều hướng nhanh" trên header (`quick-nav-dropdown`) và bottom nav
 * mobile (`mobile-bottom-nav`). Chỉ chứa route pháp luật của Legal AI.
 */
export const NAV_SECTIONS = {
  user: {
    groupLabel: 'Pháp luật',
    items: [
      {
        title: 'Trang chủ',
        url: '/',
        icon: Scale,
      },
      // {
      //   title: 'Truy vấn pháp lý',
      //   url: '/retrieval',
      //   icon: MessagesSquare,
      // },
      // {
      //   title: 'Lịch sử truy vấn',
      //   url: '/conversations',
      //   icon: History,
      // },
      {
        title: 'Hỏi đáp pháp lý',
        url: '/qa',
        icon: Sparkles,
      },
      {
        title: 'Hỏi đáp pháp lý (Stream)',
        url: '/qa-debug',
        icon: Sparkles,
      },
    ],
  },
  admin: {
    groupLabel: 'Quản trị',
    items: [
      {
        title: 'Tổng quan',
        url: '/admin/dashboard',
        icon: LayoutDashboard,
      },
      {
        title: 'Người dùng',
        url: '/admin/users',
        icon: ContactRound,
      },
      {
        title: 'Run QA',
        url: '/admin/runs',
        icon: Activity,
      },
      {
        title: 'Cấu hình',
        url: '/admin/config',
        icon: Settings2,
      },
      {
        title: 'Health',
        url: '/admin/health',
        icon: HeartPulse,
      },
      {
        title: 'Trang người dùng',
        url: '/',
        icon: Home,
      },
    ],
  },
  settings: {
    groupLabel: 'Cá nhân',
    items: [
      {
        title: 'Hồ sơ',
        url: '/profile',
        icon: UserIcon,
      },
      {
        title: 'Cài đặt',
        url: '/setting/theme',
        icon: Settings,
      },
    ],
  },
  auth: {
    groupLabel: 'Tài khoản',
    items: [
      {
        title: 'Đăng nhập',
        url: '/auth/login',
        icon: LogIn,
      },
    ],
  },
} satisfies Record<string, NavSectionData>;

export type NavSectionKey = keyof typeof NAV_SECTIONS;

export interface BottomNavItemData {
  href: string;
  label: string;
  icon: LucideIcon;
  /** So khớp chặt (`===`) thay vì `startsWith` — dùng cho trang gốc. */
  exact?: boolean;
  /** Chỉ hiển thị khi đã đăng nhập. */
  requiresAuth?: boolean;
  /** Chỉ hiển thị khi chưa đăng nhập (guest). */
  guestOnly?: boolean;
}

/**
 * Item bottom nav mobile (`< md`) cho **cả user & admin** — tách khỏi sidebar vì
 * mobile không hiển thị sidebar; nhãn rút gọn để vừa 1 hàng.
 */
export const BOTTOM_NAV: Record<'user' | 'admin', BottomNavItemData[]> = {
  user: [
    { href: '/', label: 'Trang chủ', icon: Scale, exact: true },
    // { href: '/retrieval', label: 'Truy vấn', icon: MessagesSquare },
    // { href: '/conversations', label: 'Lịch sử', icon: History, requiresAuth: true },
    { href: '/qa', label: 'Hỏi đáp', icon: Sparkles },
    { href: '/profile', label: 'Tài khoản', icon: UserIcon, requiresAuth: true },
    { href: '/auth/login', label: 'Đăng nhập', icon: LogIn, guestOnly: true },
  ],
  admin: [
    { href: '/admin/dashboard', label: 'Tổng quan', icon: LayoutDashboard, exact: true },
    { href: '/admin/users', label: 'Người dùng', icon: ContactRound },
    { href: '/admin/runs', label: 'Run', icon: Activity },
    { href: '/qa', label: 'Hỏi đáp', icon: Sparkles },
    { href: '/admin/config', label: 'Cấu hình', icon: Settings2 },
    { href: '/admin/health', label: 'Health', icon: HeartPulse },
  ],
};

/** Nhãn thống kê dùng chung cho dashboard admin (tránh lặp hằng số). */

/** Icon đại diện nhóm thống kê admin. */
export const ADMIN_ANALYTICS_ICON: LucideIcon = BarChart4;
