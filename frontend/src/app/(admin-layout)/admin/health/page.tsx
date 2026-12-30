import { PageHeader } from '@/components/common/PageHeader';
import { HealthClient } from './health-client';

export const metadata = {
  title: 'Trạng thái hệ thống',
  description: 'Kiểm tra trạng thái dịch vụ Legal AI',
};

/** Trang health đơn giản cho admin. */
export default function Page() {
  return (
    <div className="flex h-full w-full flex-col gap-4">
      <PageHeader title={metadata.title} description={metadata.description} />
      <HealthClient />
    </div>
  );
}
