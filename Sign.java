import java.io.*;
import java.util.*;
import java.security.*;
import java.security.cert.X509Certificate;
import com.android.apksig.*;
public class Sign{
 public static void main(String[] args)throws Exception{
  char[] pass=System.getenv("BUILD_PASS").toCharArray();
  KeyStore ks=KeyStore.getInstance("PKCS12");
  try(InputStream in=new FileInputStream(args.length>1?args[1]:"alpha.p12")){ks.load(in,pass);}
  var sc=new ApkSigner.SignerConfig.Builder("TEST",(PrivateKey)ks.getKey("alpha",pass),List.of((X509Certificate)ks.getCertificate("alpha"))).build();
  File out=new File(args[0]);
  new ApkSigner.Builder(List.of(sc)).setInputApk(new File("unsigned.apk")).setOutputApk(out).setMinSdkVersion(21).setV1SigningEnabled(true).setV2SigningEnabled(true).setV3SigningEnabled(true).setV4SigningEnabled(false).build().sign();
  var check=new ApkVerifier.Builder(out).setMinCheckedPlatformVersion(21).build().verify();
  System.out.println("verified="+check.isVerified()+" v1="+check.isVerifiedUsingV1Scheme()+" v2="+check.isVerifiedUsingV2Scheme()+" v3="+check.isVerifiedUsingV3Scheme()+" errors="+check.getErrors());
  if(!check.isVerified())throw new Exception();
 }
}

