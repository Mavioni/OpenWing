'use strict';
global.fetch = () => { throw new Error('Network disabled'); };
const { env } = require('@huggingface/transformers');
env.allowRemoteModels = false;
const { KokoroTTS } = require('kokoro-js');
async function main() {
  const chunks = [];
  let size = 0;
  for await (const chunk of process.stdin) {
    size += chunk.length;
    if (size > 4096) throw new Error('Input too long');
    chunks.push(chunk);
  }
  const input = Buffer.concat(chunks).toString('utf8').trim();
  if (!input || input.length > 1000) throw new Error('Invalid input');
  const model = await KokoroTTS.from_pretrained('onnx-community/Kokoro-82M-v1.0-ONNX', { dtype: 'q8', device: 'cpu' });
  const audio = await model.generate(input, { voice: 'af_heart' });
  const wav = Buffer.from(await audio.toBlob().arrayBuffer());
  if (wav.length > 16000000) throw new Error('Audio too long');
  process.stdout.write(wav);
}
main().catch(() => { console.error('Speech synthesis failed'); process.exitCode = 1; });
