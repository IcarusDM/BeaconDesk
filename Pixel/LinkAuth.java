package local.beacondesk.receiver;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/** Proof that both ends hold the pairing key, without sending it. Mirrors Receiver.proof on the PC. */
final class LinkAuth {
    private static final SecureRandom RANDOM=new SecureRandom();

    private static String hex(byte[] data){
        StringBuilder out=new StringBuilder();
        for(byte b:data)out.append(Character.forDigit((b>>4)&15,16)).append(Character.forDigit(b&15,16));
        return out.toString();
    }

    static String nonce(){
        byte[] data=new byte[16];
        RANDOM.nextBytes(data);
        return hex(data);
    }

    static String sign(String key,String role,String nonce,byte[] body){
        try{
            Mac mac=Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(key.getBytes(StandardCharsets.UTF_8),"HmacSHA256"));
            mac.update((role+"\n"+nonce).getBytes(StandardCharsets.UTF_8));
            if(body!=null){
                mac.update((byte)'\n');
                mac.update(body);
            }
            return hex(mac.doFinal());
        }catch(GeneralSecurityException e){
            throw new IllegalStateException(e);
        }
    }

    static boolean matches(String expected,String given){
        return given!=null && MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8),
            given.getBytes(StandardCharsets.UTF_8));
    }

    static byte[] read(InputStream input,int limit) throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        byte[] part=new byte[1024];
        for(int n;(n=input.read(part))>=0;){
            if(out.size()+n>limit)throw new IOException("Reply too large");
            out.write(part,0,n);
        }
        return out.toByteArray();
    }
}
