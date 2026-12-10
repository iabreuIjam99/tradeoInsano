import * as React from "react";

export interface FieldProps {
  label: string;
  id: string;
  name?: string;
  type?: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  disabled?: boolean;
  secret?: boolean;
  helper?: string;
  error?: string;
  list?: string;
}

export function Field({
  label,
  id,
  name,
  type = "text",
  value,
  onChange,
  placeholder,
  disabled = false,
  secret = false,
  helper,
  error,
  list,
}: FieldProps) {
  const showSecret = secret && value.length > 0;

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-sm font-medium text-tradeo-text">
        {label}
      </label>
      <input
        id={id}
        name={name ?? id}
        type={showSecret ? "password" : type}
        value={value}
        onChange={(event) => onChange(event.currentTarget.value)}
        disabled={disabled}
        placeholder={showSecret ? "••••" : placeholder}
        list={list}
        className="w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
      />
      {error ? (
        <p className="text-sm text-red-400">{error}</p>
      ) : helper ? (
        <p className="text-sm text-tradeo-muted">{helper}</p>
      ) : null}
    </div>
  );
}
