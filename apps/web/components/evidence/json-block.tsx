export function JsonBlock({ value }: { value: unknown }) {
  return (
    <pre className="max-h-96 overflow-auto rounded-md bg-surface-sunken p-3 font-data text-xs text-foreground-muted">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}
