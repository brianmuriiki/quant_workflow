
from brain_research.authentication import (
    authenticate,
    BrainAuthenticationError,
)

if __name__ == "__main__":
    try:
        session = authenticate()
        print("You can now use the authenticated session.")
    except BrainAuthenticationError as exc:
        print(f"\nAuthentication error: {exc}")
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("\nAuthentication cancelled.")
        raise SystemExit(1)
