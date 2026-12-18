'use client';

import { Button } from '@/components/ui/button';
import { ArrowDown, ArrowUp } from 'lucide-react';
import { useEffect, useState, RefObject } from 'react';

interface SmartScrollButtonProps {
  containerRef?: RefObject<HTMLElement | null>;
  threshold?: number;
  className?: string;
  mode?: 'auto' | 'only-up' | 'only-down';
}

export default function SmartScrollButton({
  containerRef,
  threshold = 100,
  className = 'fixed bottom-16 right-8 z-50',
  mode = 'auto',
}: SmartScrollButtonProps) {
  const [isAtBottom, setIsAtBottom] = useState(false);
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    const target = containerRef?.current || window;

    const handleScroll = () => {
      let scrollTop = 0; // Chieu cao cuộn hiện tại
      let scrollHeight = 0; // Tổng chiều cao của phần tử cuộn
      let clientHeight = 0; // Chiều cao hiển thị của phần tử cuộn

      // div, component
      if (containerRef?.current) {
        const el = containerRef.current;
        scrollTop = el.scrollTop;
        scrollHeight = el.scrollHeight;
        clientHeight = el.clientHeight;
      } else {
        // window
        scrollTop = window.scrollY || document.documentElement.scrollTop;
        scrollHeight = document.documentElement.scrollHeight;
        clientHeight = window.innerHeight;
      }

      // noi dung qua ngan thi an nut
      if (scrollHeight <= clientHeight + 50) {
        setIsAtBottom(true);
        setIsVisible(false);
        return;
      }

      const reachedBottom = scrollHeight - scrollTop - clientHeight <= threshold;
      setIsAtBottom(reachedBottom);

      if (mode === 'only-down') {
        setIsVisible(!reachedBottom);
      } else if (mode === 'only-up') {
        setIsVisible(scrollTop > threshold);
      } else {
        setIsVisible(true);
      }
    };

    handleScroll(); // Gọi ngay để kiểm tra trạng thái ban đầu

    target.addEventListener('scroll', handleScroll, { passive: true });
    window.addEventListener('resize', handleScroll); // Đảm bảo kiểm tra khi thay đổi kích thước

    return () => {
      target.removeEventListener('scroll', handleScroll);
      window.removeEventListener('resize', handleScroll);
    };
  }, [containerRef, threshold, mode]);

  const shouldScrollUp = mode === 'only-up' ? true : mode === 'only-down' ? false : isAtBottom;

  const handleClick = () => {
    const target = containerRef?.current || window;

    const maxScroll = containerRef?.current
      ? containerRef.current.scrollHeight
      : document.documentElement.scrollHeight;

    target.scrollTo({
      top: shouldScrollUp ? 0 : maxScroll,
      behavior: 'smooth',
    });
  };

  if (!isVisible) {
    return null;
  }

  return (
    <Button
      onClick={handleClick}
      aria-label={shouldScrollUp ? 'Cuộn lên trên' : 'Cuộn xuống dưới'}
      className={`h-10 w-10 rounded-full p-1 transition-all duration-200 hover:scale-105 ${className}`}
    >
      <div className="relative flex h-full w-full items-center justify-center rounded-full">
        {/* Icon Mũi tên lên */}
        <ArrowUp
          className={`absolute !h-6 !w-6 transition-all duration-300 ${
            shouldScrollUp
              ? 'scale-100 rotate-0 opacity-100'
              : 'pointer-events-none scale-75 -rotate-90 opacity-0'
          }`}
        />

        {/* Icon Mũi tên xuống */}
        <ArrowDown
          className={`absolute !h-6 !w-6 transition-all duration-300 ${
            !shouldScrollUp
              ? 'scale-100 rotate-0 opacity-100'
              : 'pointer-events-none scale-75 rotate-90 opacity-0'
          }`}
        />
      </div>
    </Button>
  );
}
