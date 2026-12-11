"""Vetores públicos RFC e limites; não usa dados/segredos reais."""
import base64
import unittest
from urllib.parse import parse_qs, urlparse, unquote
from totp_factor import TotpFactor as T


class TotpTests(unittest.TestCase):
    def test_rfc4226(self):
        expected = ['755224','287082','359152','969429','338314','254676','287922','162583','399871','520489']
        for counter, code in enumerate(expected):
            self.assertEqual(T._hotp(b'12345678901234567890', counter), code)

    def test_rfc6238_all_algorithms(self):
        times = [59,1111111109,1111111111,1234567890,2000000000,20000000000]
        vectors = {
            'sha1': (b'12345678901234567890', ['94287082','07081804','14050471','89005924','69279037','65353130']),
            'sha256': (b'12345678901234567890123456789012', ['46119246','68084774','67062674','91819424','90698825','77737706']),
            'sha512': (b'1234567890123456789012345678901234567890123456789012345678901234', ['90693936','25091201','99943326','93441116','38618901','47863826']),
        }
        for algorithm, (key, codes) in vectors.items():
            for now, code in zip(times, codes):
                with self.subTest(algorithm=algorithm, now=now):
                    self.assertEqual(T._hotp(key, T.counter(now), 8, algorithm), code)

    def test_window_replay_and_boundaries(self):
        key = b'12345678901234567890'
        secret = base64.b32encode(key).decode()
        for step in (99,100,101):
            code = T._hotp(key,step)
            self.assertEqual(T.matching_counter(secret,code,3000),step)
            self.assertIsNone(T.matching_counter(secret,code,3000,last_counter=step))
        for step in (98,102):
            self.assertIsNone(T.matching_counter(secret,T._hotp(key,step),3000))
        self.assertEqual(T.counter(29.999),0)
        self.assertEqual(T.counter(30),1)
        self.assertEqual(T.matching_counter(secret,T._hotp(key,0),0),0)

    def test_ascii_six_digits_only(self):
        secret = base64.b32encode(b'12345678901234567890').decode()
        for code in (None,287082,'28708','2870820',' 287082','287082\n','２８７０８２','٢٨٧٠٨٢'):
            self.assertIsNone(T.matching_counter(secret,code,59))
        self.assertEqual(T.matching_counter(secret,'287082',59),1)
        # RFC vector has a leading zero when reduced to six digits.
        self.assertEqual(T.matching_counter(secret,'050471',1111111111),37037037)

    def test_invalid_configuration(self):
        for secret in ('','A'*31,'A'*33,'a'*32,'0'*32,None):
            with self.assertRaises(ValueError):T.matching_counter(secret,'000000',30)
        for now in (-1,float('nan'),float('inf'),True,'30',30*2**64):
            with self.assertRaises(ValueError):T.counter(now)
        for counter in (-2,True,'1'):
            with self.assertRaises(ValueError):T.matching_counter('A'*32,'000000',30,last_counter=counter)

    def test_provisioning(self):
        secret = T.new_secret()
        self.assertEqual(len(base64.b32decode(secret)),20)
        uri = urlparse(T.provisioning_uri(secret,'nome+qa@example.invalid'))
        self.assertEqual((uri.scheme,uri.netloc),('otpauth','totp'))
        self.assertEqual(unquote(uri.path),'/TeraKron:nome+qa@example.invalid')
        fields = parse_qs(uri.query)
        self.assertEqual(fields['secret'],[secret])
        self.assertEqual(fields['period'],['30'])
        self.assertEqual(fields['digits'],['6'])
        for name in ('','x\ny','x\0y','a'*255):
            with self.assertRaises(ValueError):T.provisioning_uri(secret,name)


if __name__ == '__main__':unittest.main(verbosity=2)
