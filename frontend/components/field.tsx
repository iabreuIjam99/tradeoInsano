import * as React from "react";

export interface FieldProps {
  label: string;
  id: string;
  type?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  secret?: boolean;
  helper?: string;
  error?: string;
}

export function Field({
  label,
  id,
  type = "text",
  value,
  onChange,
  placeholder,
  disabled = false,
  secret = false,
  helper,
  error,
}: FieldProps) {
  const showSecret = secret && value.length > 0;

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium text-tradeo-text">
        {label}
      </label>
      <input
        id={id}
        type={showSecret ? "password" : type}
        value={value}
        onChange={(event) => onChange(event.currentTarget.value)}
        disabled={disabled}
        placeholder={showSecret ? "••••1234" : placeholder}
        className="w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm focus:outline-none focus:ring-1 focus:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
      />
      {error ? (
        <p className="text-sm text-red-400">{error}</p>
      ) : helper ? (
        <p className="text-sm text-tradeo-muted">{helper}</p>
      ) : null}
    </div>
  );
}
