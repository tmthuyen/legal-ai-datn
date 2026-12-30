import { PageHeader } from '@/components/common/PageHeader';
import { RunsClient } from './runs-client';

export const metadata = {
  title: 'Run QA',
  description: 'Danh sách và chi tiết các run hỏi đáp pháp lý',
};

/** Trang quản trị danh sách run QA toàn hệ thống. */
export default function Page() {
  return (
    <div className="flex h-full w-full flex-col gap-4">
      <PageHeader title={metadata.title} description={metadata.description} />
      <RunsClient />
    </div>
  );
}
