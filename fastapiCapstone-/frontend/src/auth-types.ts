export type UserRole = "admin" | "viewer";

export type UserProfile = {
  id: number;
  username: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
};

export type TokenResponse = {
  access_token: string;
  token_type: "bearer";
};