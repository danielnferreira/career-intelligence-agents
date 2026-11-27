import { executeGraphQL } from './client';
import { PROFILE_QUERY, SAVE_PROFILE_MUTATION, SAVE_PREFERENCES_MUTATION } from './queries';
import type { ProfileScreenQuery, SaveProfileMutation, SavePreferencesMutation,
  ProfileUpdateInput, SearchPreferencesInput } from './generated/graphql';

export async function loadAccount() {
  const result = await executeGraphQL<ProfileScreenQuery>(PROFILE_QUERY);
  if (!result.ok || !result.data) throw new Error(result.error ?? 'API_ERROR');
  return result.data;
}

export async function saveProfile(input: ProfileUpdateInput, version: number) {
  const result = await executeGraphQL<SaveProfileMutation, { input: ProfileUpdateInput; version: number }>(
    SAVE_PROFILE_MUTATION, { input, version });
  const value = result.data?.updateProfileV2;
  if (!result.ok || value?.error || !value?.record) throw new Error(value?.error?.message ?? result.error ?? 'API_ERROR');
  return value.record;
}

export async function savePreferences(input: SearchPreferencesInput, version: number) {
  const result = await executeGraphQL<SavePreferencesMutation, { input: SearchPreferencesInput; version: number }>(
    SAVE_PREFERENCES_MUTATION, { input, version });
  const value = result.data?.updateSearchPreferencesV2;
  if (!result.ok || value?.error || !value?.record) throw new Error(value?.error?.message ?? result.error ?? 'API_ERROR');
  return value.record;
}
