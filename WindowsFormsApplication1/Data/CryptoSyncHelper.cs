using System;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace WindowsFormsApplication1.Data
{
    /// <summary>
    /// Helper criptográfico compatible con etiquetasapp/crypto_transport.py:
    /// - Firma HMAC-SHA256 por petición con nonce anti-replay.
    /// - Cifrado Encrypt-then-MAC (AES-256-CBC + HMAC-SHA256 + Gzip opcional).
    /// - Protección local de credenciales con Windows DPAPI (CurrentUser).
    /// </summary>
    internal static class CryptoSyncHelper
    {
        internal const string EncMediaType = "application/vnd.pti.enc+json";
        internal const string EncVersion = "v1";
        private const string EncAlgorithm = "A256CBC-HS256";
        private const int GzipThresholdBytes = 512;

        internal static byte[] ParseHexKey(string hexKey)
        {
            if (string.IsNullOrWhiteSpace(hexKey))
                return null;
            string clean = hexKey.Trim();
            if (clean.Length != 64)
                return null;
            var result = new byte[32];
            for (int i = 0; i < 32; i++)
            {
                if (!byte.TryParse(clean.Substring(i * 2, 2), System.Globalization.NumberStyles.HexNumber,
                    System.Globalization.CultureInfo.InvariantCulture, out result[i]))
                    return null;
            }
            return result;
        }

        internal static byte[] DeriveInstallationKey(byte[] fixedKey, Guid installation)
        {
            using (var hmac = new HMACSHA256(fixedKey))
                return hmac.ComputeHash(Encoding.ASCII.GetBytes($"pti-install-v1:{installation:D}"));
        }

        internal static void DeriveKeys(byte[] masterKey, out byte[] kAuth, out byte[] kEnc, out byte[] kMac)
        {
            if (masterKey == null || masterKey.Length != 32)
                throw new ArgumentException("La llave maestra debe tener 32 bytes.", nameof(masterKey));

            using (var hmac = new HMACSHA256(masterKey))
            {
                kAuth = hmac.ComputeHash(Encoding.ASCII.GetBytes("pti-v1-auth"));
                kEnc = hmac.ComputeHash(Encoding.ASCII.GetBytes("pti-v1-enc"));
                kMac = hmac.ComputeHash(Encoding.ASCII.GetBytes("pti-v1-mac"));
            }
        }

        internal static bool ConstantTimeEquals(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length)
                return false;
            int diff = 0;
            for (int i = 0; i < a.Length; i++)
                diff |= a[i] ^ b[i];
            return diff == 0;
        }

        internal static string ComputeRequestSignature(
            byte[] masterKey,
            string nonce,
            long timestamp,
            string method,
            string pathWithQuery,
            byte[] body)
        {
            DeriveKeys(masterKey, out byte[] kAuth, out _, out _);
            byte[] bodyBytes = body ?? Array.Empty<byte>();
            string bodyHash;
            using (var sha = SHA256.Create())
            {
                bodyHash = ToLowerHex(sha.ComputeHash(bodyBytes));
            }
            string canonical = $"{nonce}|{timestamp}|{method.ToUpperInvariant()}|{pathWithQuery}|{bodyHash}";
            using (var hmac = new HMACSHA256(kAuth))
            {
                return ToLowerHex(hmac.ComputeHash(Encoding.UTF8.GetBytes(canonical)));
            }
        }

        internal static string EncryptPayload(byte[] masterKey, string plainTextJson, string nonce = "", int httpStatus = 0)
        {
            DeriveKeys(masterKey, out _, out byte[] kEnc, out byte[] kMac);
            byte[] rawBytes = Encoding.UTF8.GetBytes(plainTextJson ?? "");
            byte[] dataToEncrypt;
            string comp;
            if (rawBytes.Length > GzipThresholdBytes)
            {
                dataToEncrypt = GzipCompress(rawBytes);
                comp = "gzip";
            }
            else
            {
                dataToEncrypt = rawBytes;
                comp = "none";
            }

            byte[] iv = new byte[16];
            using (var rng = RandomNumberGenerator.Create())
            {
                rng.GetBytes(iv);
            }

            byte[] ct;
            using (var aes = Aes.Create())
            {
                aes.KeySize = 256;
                aes.Mode = CipherMode.CBC;
                aes.Padding = PaddingMode.PKCS7;
                aes.Key = kEnc;
                aes.IV = iv;
                using (var ms = new MemoryStream())
                using (var cs = new CryptoStream(ms, aes.CreateEncryptor(), CryptoStreamMode.Write))
                {
                    cs.Write(dataToEncrypt, 0, dataToEncrypt.Length);
                    cs.FlushFinalBlock();
                    ct = ms.ToArray();
                }
            }

            byte[] headerMeta = Encoding.ASCII.GetBytes($"v1|{EncAlgorithm}|{comp}|{nonce ?? ""}|{httpStatus}");
            byte[] tag;
            using (var hmac = new HMACSHA256(kMac))
            using (var macStream = new MemoryStream(headerMeta.Length + iv.Length + ct.Length))
            {
                macStream.Write(headerMeta, 0, headerMeta.Length);
                macStream.Write(iv, 0, iv.Length);
                macStream.Write(ct, 0, ct.Length);
                tag = hmac.ComputeHash(macStream.ToArray());
            }

            var envelope = new JObject
            {
                ["v"] = 1,
                ["alg"] = EncAlgorithm,
                ["comp"] = comp,
                ["iv"] = Convert.ToBase64String(iv),
                ["ct"] = Convert.ToBase64String(ct),
                ["tag"] = Convert.ToBase64String(tag),
            };
            return envelope.ToString(Formatting.None);
        }

        internal static string DecryptPayload(byte[] masterKey, string envelopeJson, string nonce = "", int httpStatus = 0)
        {
            var envelope = JObject.Parse(envelopeJson);
            if (envelope["v"]?.Value<int>() != 1 || envelope["alg"]?.Value<string>() != EncAlgorithm)
                throw new CryptographicException("Versión o algoritmo de cifrado no soportado.");

            string comp = envelope["comp"]?.Value<string>();
            if (comp != "none" && comp != "gzip")
                throw new CryptographicException("Modo de compresión no soportado.");

            byte[] iv = Convert.FromBase64String(envelope["iv"]?.Value<string>() ?? "");
            byte[] ct = Convert.FromBase64String(envelope["ct"]?.Value<string>() ?? "");
            byte[] tag = Convert.FromBase64String(envelope["tag"]?.Value<string>() ?? "");

            if (iv.Length != 16 || ct.Length == 0 || ct.Length % 16 != 0 || tag.Length != 32)
                throw new CryptographicException("Longitudes inválidas en sobre cifrado.");

            DeriveKeys(masterKey, out _, out byte[] kEnc, out byte[] kMac);
            byte[] headerMeta = Encoding.ASCII.GetBytes($"v1|{EncAlgorithm}|{comp}|{nonce ?? ""}|{httpStatus}");
            byte[] expectedTag;
            using (var hmac = new HMACSHA256(kMac))
            using (var macStream = new MemoryStream(headerMeta.Length + iv.Length + ct.Length))
            {
                macStream.Write(headerMeta, 0, headerMeta.Length);
                macStream.Write(iv, 0, iv.Length);
                macStream.Write(ct, 0, ct.Length);
                expectedTag = hmac.ComputeHash(macStream.ToArray());
            }

            if (!ConstantTimeEquals(tag, expectedTag))
                throw new CryptographicException("Etiqueta HMAC inválida en sobre cifrado.");

            byte[] plainBytes;
            using (var aes = Aes.Create())
            {
                aes.KeySize = 256;
                aes.Mode = CipherMode.CBC;
                aes.Padding = PaddingMode.PKCS7;
                aes.Key = kEnc;
                aes.IV = iv;
                using (var ms = new MemoryStream())
                using (var cs = new CryptoStream(ms, aes.CreateDecryptor(), CryptoStreamMode.Write))
                {
                    cs.Write(ct, 0, ct.Length);
                    cs.FlushFinalBlock();
                    plainBytes = ms.ToArray();
                }
            }

            if (comp == "gzip")
                plainBytes = GzipDecompress(plainBytes);

            return Encoding.UTF8.GetString(plainBytes);
        }

        internal static string ProtectSecret(string plainText)
        {
            if (string.IsNullOrEmpty(plainText))
                return "";
            byte[] raw = Encoding.UTF8.GetBytes(plainText);
            byte[] protectedBytes = ProtectedData.Protect(raw, null, DataProtectionScope.CurrentUser);
            return Convert.ToBase64String(protectedBytes);
        }

        internal static string UnprotectSecret(string protectedBase64)
        {
            if (string.IsNullOrEmpty(protectedBase64))
                return "";
            byte[] protectedBytes = Convert.FromBase64String(protectedBase64);
            byte[] raw = ProtectedData.Unprotect(protectedBytes, null, DataProtectionScope.CurrentUser);
            return Encoding.UTF8.GetString(raw);
        }

        private static byte[] GzipCompress(byte[] input)
        {
            using (var output = new MemoryStream())
            {
                using (var gzip = new GZipStream(output, CompressionLevel.Optimal, leaveOpen: true))
                {
                    gzip.Write(input, 0, input.Length);
                }
                return output.ToArray();
            }
        }

        private static byte[] GzipDecompress(byte[] input)
        {
            using (var source = new MemoryStream(input))
            using (var gzip = new GZipStream(source, CompressionMode.Decompress))
            using (var output = new MemoryStream())
            {
                gzip.CopyTo(output);
                return output.ToArray();
            }
        }

        private static string ToLowerHex(byte[] bytes)
        {
            var sb = new StringBuilder(bytes.Length * 2);
            for (int i = 0; i < bytes.Length; i++)
                sb.Append(bytes[i].ToString("x2", System.Globalization.CultureInfo.InvariantCulture));
            return sb.ToString();
        }
    }
}

