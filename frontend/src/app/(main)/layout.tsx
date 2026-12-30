'use client';

import UserLayout from '@/components/layout/UserLayout';
import React from 'react';

function MainLayout({ children }: { children: React.ReactNode }) {
  return <UserLayout>{children}</UserLayout>;
}

export default MainLayout;
