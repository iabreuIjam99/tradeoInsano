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
  min?: number | string;
  max?: number | string;
  step?: number | string;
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
  min,
  max,
  step,
}: FieldProps) {
  const showSecret = secret && value.length > 0;
  const errorId = `${id}-error`;
  const helperId = `${id}-helper`;
  const describedBy = error ? errorId : helper ? helperId : undefined;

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
        min={min}
        max={max}
        step={step}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className="w-full rounded-lg border border-tradeo-border bg-tradeo-bg text-tradeo-text placeholder-tradeo-muted/70 text-sm px-3 py-2 focus:outline-none focus-visible:ring-1 focus-visible:ring-tradeo-accent transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
      />
      {error ? (
        <p id={errorId} className="text-sm text-red-400">
          {error}
        </p>
      ) : helper ? (
        <p id={helperId} className="text-sm text-tradeo-muted">
          {helper}
        </p>
      ) : null}
    </div>
  );
}
