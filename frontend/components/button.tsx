import * as React from "react";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "ghost" | "danger";
}

export function Button({
  className = "",
  variant = "primary",
  disabled,
  children,
  ...props
}: ButtonProps) {
  const base =
    "inline-flex items-center justify-center rounded-lg font-medium text-sm transition-colors disabled:opacity-50 disabled:pointer-events-none focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent";
  const variants: Record<string, string> = {
    primary: "bg-tradeo-accent text-white hover:bg-[#6d28d9]",
    ghost:
      "border border-tradeo-border bg-transparent text-tradeo-text hover:bg-[#151519]",
    danger:
      "border border-tradeo-border bg-transparent text-tradeo-text hover:bg-[#4c1d1d]",
  };

  return (
    <button
      className={`${base} ${variants[variant]} ${className}`}
      disabled={disabled}
      {...props}
    >
      {children}
    </button>
  );
}
