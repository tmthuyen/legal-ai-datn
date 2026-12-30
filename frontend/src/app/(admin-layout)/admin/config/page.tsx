import { PageHeader } from '@/components/common/PageHeader';
import { ConfigClient } from './config-client';

export const metadata = {
  title: 'Cấu hình hệ thống',
  description: 'Xem và cập nhật cấu hình runtime của Legal AI',
};

/** Trang quản trị cấu hình runtime dạng JSON. */
export default function Page() {
  return (
    <div className="flex h-full w-full flex-col gap-4">
      <PageHeader title={metadata.title} description={metadata.description} />
      <ConfigClient />
    </div>
  );
}
