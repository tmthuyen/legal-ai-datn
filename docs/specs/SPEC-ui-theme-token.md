Dạ, đây là bộ token **trung tính, độc lập hoàn toàn với màu chủ đạo**. Chỉ `--primary`, `--primary-foreground`, `--ring` đổi theo theme, mọi thứ dưới đây giữ nguyên.

## 1. Nền & tầng

| Token                  | Light     | Dark      | Dùng cho             |
| ---------------------- | --------- | --------- | -------------------- |
| `--background`         | `#f7f7f8` | `#09090b` | Nền trang            |
| `--foreground`         | `#0a0a0b` | `#fafafa` | Chữ chính            |
| `--card`               | `#ffffff` | `#111113` | Card, panel          |
| `--card-foreground`    | `#0a0a0b` | `#fafafa` | Chữ trong card       |
| `--popover`            | `#ffffff` | `#151518` | Dropdown, dialog     |
| `--popover-foreground` | `#0a0a0b` | `#fafafa` | Chữ trong popover    |
| `--surface`            | `#f2f2f4` | `#141417` | Code block, vùng lõm |
| `--surface-foreground` | `#3f3f46` | `#a1a1aa` | Chữ trên surface     |

## 2. Trung tính (secondary, muted, accent, viền)

| Token                    | Light     | Dark        | Dùng cho           |
| ------------------------ | --------- | ----------- | ------------------ |
| `--secondary`            | `#f0f0f2` | `#1c1c20`   | Nút phụ, badge     |
| `--secondary-foreground` | `#18181b` | `#fafafa`   | Chữ trên secondary |
| `--muted`                | `#f0f0f2` | `#1c1c20`   | Skeleton, tab nền  |
| `--muted-foreground`     | `#6b6b76` | `#a1a1aa`   | Mô tả, placeholder |
| `--accent`               | `#ebebef` | `#27272c`   | Hover, selected    |
| `--accent-foreground`    | `#18181b` | `#fafafa`   | Chữ khi hover      |
| `--border`               | `#e4e4e8` | `#ffffff14` | Viền card, divider |
| `--input`                | `#dcdce1` | `#ffffff1f` | Viền input         |

## 3. Trạng thái (ngữ nghĩa, cố định)

| Token           | Light     | Dark      | Foreground (L / D) |
| --------------- | --------- | --------- | ------------------ |
| `--destructive` | `#dc2626` | `#dc2626` | `#fff` / `#fff`    |
| `--success`     | `#15803d` | `#22c55e` | `#fff` / `#052e16` |
| `--warning`     | `#b45309` | `#f59e0b` | `#fff` / `#451a03` |
| `--info`        | `#2563eb` | `#3b82f6` | `#fff` / `#0a0a0a` |

Giá trị light đã chọn đậm hơn bản trước để chữ trắng đạt contrast ≥ 4.5:1.

## 4. Chart (bảng màu cố định, nhiều hue)

| Token       | Light     | Dark      |
| ----------- | --------- | --------- |
| `--chart-1` | `#3b82f6` | `#60a5fa` |
| `--chart-2` | `#10b981` | `#34d399` |
| `--chart-3` | `#f59e0b` | `#fbbf24` |
| `--chart-4` | `#8b5cf6` | `#a78bfa` |
| `--chart-5` | `#ec4899` | `#f472b6` |

Chart nên dùng nhiều hue khác nhau để phân biệt series. Đừng derive từ primary như em gợi ý ở trên (sai ý, em xin rút lại).

## 5. Sidebar

| Token                          | Light                       | Dark                        | Theo primary?        |
| ------------------------------ | --------------------------- | --------------------------- | -------------------- |
| `--sidebar`                    | `#fafafa`                   | `#0e0e11`                   | Không                |
| `--sidebar-foreground`         | `#0a0a0b`                   | `#fafafa`                   | Không                |
| `--sidebar-accent`             | `#ebebef`                   | `#1f1f24`                   | Không                |
| `--sidebar-accent-foreground`  | `#18181b`                   | `#fafafa`                   | Không                |
| `--sidebar-border`             | `#e4e4e8`                   | `#ffffff14`                 | Không                |
| `--sidebar-primary`            | `var(--primary)`            | `var(--primary)`            | **Có** (item active) |
| `--sidebar-primary-foreground` | `var(--primary-foreground)` | `var(--primary-foreground)` | **Có**               |
| `--sidebar-ring`               | `var(--ring)`               | `var(--ring)`               | **Có**               |

## 6. Shadow, code, selection

| Token                 | Light                                                  | Dark                                           |
| --------------------- | ------------------------------------------------------ | ---------------------------------------------- |
| `--shadow-card`       | `0 1px 2px #0000000a, 0 8px 24px -8px #00000014`       | `0 0 0 1px #ffffff0d, 0 8px 24px -8px #0009`   |
| `--shadow-card-hover` | `0 2px 4px #0000000d, 0 16px 40px -12px #00000024`     | `0 0 0 1px #ffffff1f, 0 16px 40px -12px #000c` |
| `--code-highlight`    | `#ececf0`                                              | `#27272c`                                      |
| `--code-number`       | `#8a8a94`                                              | `#8a8a94`                                      |
| `--selection`         | `color-mix(in oklab, var(--primary) 30%, transparent)` | giống light                                    |

## CSS gọn

```css
:root {
  --radius: 0.625rem;
  --background: #f7f7f8;
  --foreground: #0a0a0b;
  --card: #fff;
  --card-foreground: #0a0a0b;
  --popover: #fff;
  --popover-foreground: #0a0a0b;
  --surface: #f2f2f4;
  --surface-foreground: #3f3f46;
  --secondary: #f0f0f2;
  --secondary-foreground: #18181b;
  --muted: #f0f0f2;
  --muted-foreground: #6b6b76;
  --accent: #ebebef;
  --accent-foreground: #18181b;
  --border: #e4e4e8;
  --input: #dcdce1;
  --destructive: #dc2626;
  --destructive-foreground: #fff;
  --success: #15803d;
  --success-foreground: #fff;
  --warning: #b45309;
  --warning-foreground: #fff;
  --info: #2563eb;
  --info-foreground: #fff;
  --chart-1: #3b82f6;
  --chart-2: #10b981;
  --chart-3: #f59e0b;
  --chart-4: #8b5cf6;
  --chart-5: #ec4899;
  --sidebar: #fafafa;
  --sidebar-foreground: #0a0a0b;
  --sidebar-accent: #ebebef;
  --sidebar-accent-foreground: #18181b;
  --sidebar-border: #e4e4e8;
  --sidebar-primary: var(--primary);
  --sidebar-primary-foreground: var(--primary-foreground);
  --sidebar-ring: var(--ring);
  --shadow-card: 0 1px 2px #0000000a, 0 8px 24px -8px #00000014;
  --shadow-card-hover: 0 2px 4px #0000000d, 0 16px 40px -12px #00000024;
}

.dark {
  --background: #09090b;
  --foreground: #fafafa;
  --card: #111113;
  --card-foreground: #fafafa;
  --popover: #151518;
  --popover-foreground: #fafafa;
  --surface: #141417;
  --surface-foreground: #a1a1aa;
  --secondary: #1c1c20;
  --secondary-foreground: #fafafa;
  --muted: #1c1c20;
  --muted-foreground: #a1a1aa;
  --accent: #27272c;
  --accent-foreground: #fafafa;
  --border: #ffffff14;
  --input: #ffffff1f;
  --destructive: #dc2626;
  --destructive-foreground: #fff;
  --success: #22c55e;
  --success-foreground: #052e16;
  --warning: #f59e0b;
  --warning-foreground: #451a03;
  --info: #3b82f6;
  --info-foreground: #0a0a0a;
  --chart-1: #60a5fa;
  --chart-2: #34d399;
  --chart-3: #fbbf24;
  --chart-4: #a78bfa;
  --chart-5: #f472b6;
  --sidebar: #0e0e11;
  --sidebar-foreground: #fafafa;
  --sidebar-accent: #1f1f24;
  --sidebar-accent-foreground: #fafafa;
  --sidebar-border: #ffffff14;
  --shadow-card: 0 0 0 1px #ffffff0d, 0 8px 24px -8px #0009;
  --shadow-card-hover: 0 0 0 1px #ffffff1f, 0 16px 40px -12px #000c;
}
```

Các block `[data-theme]` của anh chỉ còn cần `--primary`, `--primary-foreground`, `--ring`. **Xóa `--accent` và `--accent-foreground`** khỏi từng preset, vì giờ accent là trung tính.

Nếu muốn hover/selected hơi ngả theo màu chủ đạo, thêm `color-mix(in oklab, var(--primary) 8%, var(--accent))` cho `--accent`, nhưng như vậy là cho nó đổi theo theme lại.
