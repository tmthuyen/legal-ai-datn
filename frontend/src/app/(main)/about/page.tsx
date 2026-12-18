import { PageHeader } from '@/components/common/PageHeader';
import type { Metadata } from 'next';

export const metadata: Metadata = {
  title: 'Về chúng tôi — Legal AI',
};

export default function AboutPage() {
  return (
    <div className="w-full space-y-6 pb-10">
      <PageHeader title="Về chúng tôi" description="Giới thiệu về Legal AI" />

      <div className="text-muted-foreground max-w-3xl space-y-4 text-sm leading-relaxed">
        <p>
          <strong className="text-foreground">Legal AI</strong> là trợ lý pháp luật Việt Nam về Dân
          sự, Hôn nhân - gia đình.
        </p>
      </div>
    </div>
  );
}
