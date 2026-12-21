import { useEffect, useState } from "react";
import { fetchAuthConfig, socialLoginStartUrl, type AuthSocialProvider } from "../api";

type Props = {
  next?: string;
  product?: string;
  className?: string;
  labelPrefix?: string;
};

export default function SocialLoginButtons({
  next = "/app",
  product = "",
  className = "",
  labelPrefix = "Continue with",
}: Props) {
  const [providers, setProviders] = useState<AuthSocialProvider[]>([]);

  useEffect(() => {
    fetchAuthConfig()
      .then((cfg) => setProviders((cfg.socialProviders || []).filter((row) => row.available)))
      .catch(() => setProviders([]));
  }, []);

  if (providers.length === 0) return null;

  return (
    <div className={`social-login-buttons ${className}`.trim()}>
      {providers.map((provider) => (
        <a
          key={provider.id}
          className="btn btn-secondary social-login-btn"
          href={socialLoginStartUrl(provider.id, next, product)}
        >
          {labelPrefix} {provider.name}
        </a>
      ))}
    </div>
  );
}
