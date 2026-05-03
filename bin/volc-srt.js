#!/usr/bin/env node
/**
 * volc-srt CLI - Node.js wrapper for volc_srt.py
 * 
 * This script locates the Python script relative to this file and
 * spawns the Python interpreter with all CLI arguments forwarded.
 *
 * Supports: python3, python, py (Windows)
 */

const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');

// Locate the Python script relative to this wrapper
const scriptDir = __dirname;
const pythonScript = path.join(scriptDir, '..', 'volc_srt.py');

if (!fs.existsSync(pythonScript)) {
  console.error('[ERR]  Cannot find volc_srt.py at:', pythonScript);
  process.exit(1);
}

// Try to find a working Python interpreter
function findPython() {
  // On Windows, try 'py' first (the Python launcher)
  const candidates = process.platform === 'win32'
    ? ['py', 'python', 'python3']
    : ['python3', 'python'];

  for (const cmd of candidates) {
    try {
      const result = require('child_process').spawnSync(cmd, ['--version'], { stdio: 'pipe' });
      if (result.status === 0) {
        return cmd;
      }
    } catch (_) {
      // try next
    }
  }
  return 'python'; // fallback
}

const pythonCmd = findPython();
const args = [pythonScript, ...process.argv.slice(2)];

const child = spawn(pythonCmd, args, { stdio: 'inherit' });

child.on('error', (err) => {
  console.error(`[ERR]  Failed to start Python (${pythonCmd}):`, err.message);
  console.error('       Please install Python 3.7+ and ensure it is in your PATH.');
  process.exit(1);
});

child.on('exit', (code) => {
  process.exit(code);
});
