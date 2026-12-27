// GENERATED-STRUCTURE: hand-edited Desktop module. Edit this file, then run
// node hermes_dockyard_plugin/desktop/build.mjs to regenerate plugin.js.
//
// A Hermes profile without the plugin's backend (a second profile,
// 10/10/2026). The Desktop half is the same for every profile, so the sidebar
// still offers Project Stewardship; every call to the backend then fails with
// the host's "404: Plugin not found". That is a setting to change, not a
// broken page: say so and how, instead of the error card (owner decision
// 11/10/2026). "plugins enable" was wrong here: Hermes installs plugins per
// profile, so in this one there was nothing to enable (27/12/2026).
export const PLUGIN_OFF_TITLE = 'Project Stewardship is not switched on for this profile'
export const PLUGIN_OFF_DETAIL = 'Your projects are in the profile you set it up in, usually default. Switch to that profile to see them; nothing is lost.'
export const PLUGIN_OFF_NEXT_STEP = 'The bots of this profile can use it too: its tools, and the memory of the project they work on. For that, install the same version in this profile:'
export const PLUGIN_OFF_COMMAND = 'hermes -p <profile> plugins install Sahil-SS9/hermes-project-stewardship --enable'

// The host's own words when the plugin's backend is not enabled for the
// profile. The status may come with or without the colon.
const PLUGIN_OFF = /^404:?\s*Plugin not found\b/i

export function isPluginOffError(error) {
  return error?.pluginOff === true || PLUGIN_OFF.test(String(error?.message ?? error ?? ''))
}
