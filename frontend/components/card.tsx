import * as React from "react";

export interface CardProps {
  children: React.ReactNode;
  className?: string;
}

export function Card({ children, className = "" }: CardProps) {
  return (
    <div
      className={`border border-tradeo-border bg-tradeo-panel rounded-[12px] ${className}`}
    >
      {children}
    </div>
  );
}
