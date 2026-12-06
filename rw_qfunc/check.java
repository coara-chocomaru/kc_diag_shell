private static boolean isTransferAvailable() {
    try {
        Class.forName("jp.kyocera.internal.clomask.Transfer");
        return true;
    } catch (Throwable t) {
        return false;
    }
}
