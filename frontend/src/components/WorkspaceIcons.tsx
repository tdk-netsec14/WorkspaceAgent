interface IconProps {
  size?: number;
  className?: string;
}

export function BrandMark({ size = 28, className }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 28 28" fill="none"
      aria-hidden="true" className={className}>
      <rect width="28" height="28" rx="6" fill="#1F1B18" />
      <path d="M8 10.5L11.5 18L14 12.5L16.5 18L20 10.5"
        stroke="#55DE98" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function GoogleSignInIcon({ size = 18, className }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true"
      className={className}>
      <path fill="currentColor"
        d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81Z" />
    </svg>
  );
}

export type WorkspaceProduct = "sheets" | "gmail" | "calendar";

export function ProductIcon({
  product, size = 20, className,
}: IconProps & { product: WorkspaceProduct }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24"
      aria-hidden="true" className={className}>
      {product === "sheets" ? (
        <>
          <rect x="3" y="3" width="18" height="18" rx="2" fill="#0F9D58" />
          <path d="M7 9h10M7 13h10M7 17h10M11 9v8"
            stroke="#FFFFFF" strokeWidth="1.5" />
        </>
      ) : product === "gmail" ? (
        <path fill="#EA4335"
          d="M20 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2Zm0 4-8 5-8-5V6l8 5 8-5v2Z" />
      ) : (
        <>
          <rect x="3" y="4" width="18" height="17" rx="2" fill="#4285F4" />
          <rect x="6" y="9" width="12" height="9" rx="1" fill="#FFFFFF" />
          <path d="M8 2v4M16 2v4" stroke="#1A73E8"
            strokeWidth="2" strokeLinecap="round" />
        </>
      )}
    </svg>
  );
}
